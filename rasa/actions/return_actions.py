"""Custom actions and form validator for the return request workflow."""

from __future__ import annotations

import logging
import re
from typing import Any, Dict, List, Optional, Text

from rasa_sdk import Action, FormValidationAction, Tracker
from rasa_sdk.events import ActiveLoop, EventType, SlotSet
from rasa_sdk.executor import CollectingDispatcher
from rasa_sdk.types import DomainDict

from .backend_client import (
    BackendAPIError,
    BackendClient,
    BackendUnavailableError,
    get_default_backend_client,
)

logger = logging.getLogger(__name__)

_ORDER_CODE_SEARCH = re.compile(r"\b(ORD-\d{4,})\b", re.IGNORECASE)
_MIN_REASON_LENGTH = 3
_MAX_REASON_LENGTH = 300
_INELIGIBLE_MARKER_SLOT = "_order_ineligible"


def _reset_return_slots() -> List[EventType]:
    """Return events clearing all return form slots and pending confirmation."""
    return [
        SlotSet("order_code", None),
        SlotSet("return_reason", None),
        SlotSet("pending_confirmation", "none"),
    ]


def _extract_order_code(raw_value: Any) -> Optional[str]:
    """Normalize and extract an ``ORD-XXXX`` code from user input."""
    if raw_value is None:
        return None
    match = _ORDER_CODE_SEARCH.search(str(raw_value).strip())
    return match.group(1).upper() if match else None


def _merged_slot_values(
    tracker: Tracker,
    events: List[EventType],
) -> Dict[Text, Any]:
    """Overlay SlotSet events from the current turn onto tracker slot values."""
    values: Dict[Text, Any] = dict(tracker.slots)
    for event in events:
        if event.get("event") == "slot":
            values[event["name"]] = event.get("value")
    return values


class ValidateReturnForm(FormValidationAction):
    """Validates `order_code` (format, existence, eligibility) and `return_reason`."""

    def __init__(self, backend_client: Optional[BackendClient] = None) -> None:
        """
        Initialize the validator with an optional injectable backend client.

        Args:
            backend_client: Optional ``BackendClient`` override for testing.
        """
        super().__init__()
        self._client = backend_client or get_default_backend_client()

    def name(self) -> Text:
        """Return the Rasa action name."""
        return "validate_return_form"

    async def validate_order_code(
        self,
        slot_value: Any,
        dispatcher: CollectingDispatcher,
        tracker: Tracker,
        domain: DomainDict,
    ) -> Dict[Text, Any]:
        """Validate order code format, existence, and return eligibility."""
        order_code = _extract_order_code(slot_value)
        if order_code is None:
            dispatcher.utter_message(response="utter_invalid_order_code_format")
            return {"order_code": None}

        try:
            order = await self._client.get_order(order_code)
        except BackendAPIError as exc:
            if exc.status_code == 404:
                dispatcher.utter_message(response="utter_order_not_found")
            else:
                dispatcher.utter_message(response="utter_invalid_order_code_format")
            return {"order_code": None}
        except BackendUnavailableError:
            dispatcher.utter_message(response="utter_backend_unavailable")
            return {"order_code": None}

        if not order.get("eligible_for_return", False):
            reason = order.get("ineligibility_reason")
            dispatcher.utter_message(response="utter_order_not_eligible")
            if reason:
                dispatcher.utter_message(text=str(reason))
            return {
                "order_code": None,
                "return_reason": None,
                _INELIGIBLE_MARKER_SLOT: True,
            }

        return {"order_code": str(order.get("order_code", order_code)).upper()}

    async def validate_return_reason(
        self,
        slot_value: Any,
        dispatcher: CollectingDispatcher,
        tracker: Tracker,
        domain: DomainDict,
    ) -> Dict[Text, Any]:
        """Validate return reason length (3 to 300 trimmed characters)."""
        cleaned = str(slot_value or "").strip()
        if len(cleaned) < _MIN_REASON_LENGTH or len(cleaned) > _MAX_REASON_LENGTH:
            dispatcher.utter_message(response="utter_invalid_return_reason")
            return {"return_reason": None}
        return {"return_reason": cleaned}

    async def run(
        self,
        dispatcher: CollectingDispatcher,
        tracker: Tracker,
        domain: DomainDict,
    ) -> List[EventType]:
        """Deactivate on ineligible orders, or set ``pending_confirmation='return'``."""
        events = await super().run(dispatcher, tracker, domain)

        ineligible_triggered = any(
            event.get("event") == "slot" and event.get("name") == _INELIGIBLE_MARKER_SLOT
            for event in events
        )
        if ineligible_triggered:
            return [
                *_reset_return_slots(),
                SlotSet("requested_slot", None),
                ActiveLoop(None),
            ]

        merged = _merged_slot_values(tracker, events)
        if merged.get("order_code") and merged.get("return_reason"):
            events.append(SlotSet("pending_confirmation", "return"))
        return events


class ActionCreateReturn(Action):
    """Creates a confirmed return request via the FastAPI backend."""

    def __init__(self, backend_client: Optional[BackendClient] = None) -> None:
        """
        Initialize the action with an optional injectable backend client.

        Args:
            backend_client: Optional ``BackendClient`` override for testing.
        """
        super().__init__()
        self._client = backend_client or get_default_backend_client()

    def name(self) -> Text:
        """Return the Rasa action name."""
        return "action_create_return"

    async def run(
        self,
        dispatcher: CollectingDispatcher,
        tracker: Tracker,
        domain: DomainDict,
    ) -> List[EventType]:
        """Submit `POST /api/v1/returns`, utter outcome, and reset return slots."""
        order_code = tracker.get_slot("order_code")
        return_reason = tracker.get_slot("return_reason")

        if not order_code or not return_reason:
            dispatcher.utter_message(response="utter_return_failed")
            return _reset_return_slots()

        try:
            created = await self._client.create_return(
                order_code=str(order_code),
                reason=str(return_reason),
            )
        except BackendAPIError as exc:
            logger.warning("Return creation rejected by backend: %s", exc.message)
            if exc.error_code in ("ORDER_NOT_ELIGIBLE", "DUPLICATE_RETURN"):
                dispatcher.utter_message(response="utter_order_not_eligible")
                dispatcher.utter_message(text=exc.message)
            else:
                dispatcher.utter_message(response="utter_return_failed")
            return _reset_return_slots()
        except BackendUnavailableError:
            dispatcher.utter_message(response="utter_backend_unavailable")
            return [SlotSet("pending_confirmation", "none")]

        return_code = str(created.get("return_code", ""))
        dispatcher.utter_message(
            response="utter_return_created",
            last_return_code=return_code,
        )
        return [SlotSet("last_return_code", return_code), *_reset_return_slots()]


class ActionResetReturnSlots(Action):
    """Clears return workflow slots and resets pending confirmation."""

    def name(self) -> Text:
        """Return the Rasa action name."""
        return "action_reset_return_slots"

    async def run(
        self,
        dispatcher: CollectingDispatcher,
        tracker: Tracker,
        domain: DomainDict,
    ) -> List[EventType]:
        """Return SlotSet events resetting the return workflow state."""
        return _reset_return_slots()
