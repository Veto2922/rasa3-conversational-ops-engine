"""Custom actions and form validator for the shoe order workflow."""

from __future__ import annotations

import logging
import re
from typing import Any, Dict, List, Optional, Text

from rasa_sdk import Action, FormValidationAction, Tracker
from rasa_sdk.events import EventType, SlotSet
from rasa_sdk.executor import CollectingDispatcher
from rasa_sdk.types import DomainDict

from .backend_client import (
    BackendAPIError,
    BackendClient,
    BackendUnavailableError,
    get_default_backend_client,
)

logger = logging.getLogger(__name__)

_SIZE_PATTERN = re.compile(r"\d+(?:\.\d+)?")
_NAME_ALLOWED_PATTERN = re.compile(r"^[A-Za-z][A-Za-z\s'\-.]{1,79}$")
_MIN_SHOE_SIZE = 1.0
_MAX_SHOE_SIZE = 50.0


def _reset_order_slots() -> List[EventType]:
    """Return events clearing all order form slots and pending confirmation."""
    return [
        SlotSet("shoe_model", None),
        SlotSet("shoe_size", None),
        SlotSet("customer_name", None),
        SlotSet("matched_shoe_id", None),
        SlotSet("matched_shoe_price", None),
        SlotSet("pending_confirmation", "none"),
    ]


def _format_size(size_value: float) -> str:
    """Format whole shoe sizes without trailing `.0` (e.g. ``42`` vs ``42.5``)."""
    return str(int(size_value)) if float(size_value).is_integer() else f"{size_value:g}"


def _parse_shoe_size(raw_value: Any) -> Optional[float]:
    """Extract and range-check a numeric shoe size from user text."""
    if raw_value is None:
        return None
    match = _SIZE_PATTERN.search(str(raw_value).strip())
    if not match:
        return None
    parsed = float(match.group(0))
    if parsed < _MIN_SHOE_SIZE or parsed > _MAX_SHOE_SIZE:
        return None
    return parsed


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


class ValidateOrderForm(FormValidationAction):
    """Validates `shoe_model`, `shoe_size` (+ stock), and `customer_name`."""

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
        return "validate_order_form"

    async def validate_shoe_model(
        self,
        slot_value: Any,
        dispatcher: CollectingDispatcher,
        tracker: Tracker,
        domain: DomainDict,
    ) -> Dict[Text, Any]:
        """Verify the requested shoe model exists in the backend catalog."""
        raw_model = str(slot_value or "").strip()
        if not raw_model:
            dispatcher.utter_message(response="utter_invalid_shoe_model")
            return {
                "shoe_model": None,
                "matched_shoe_id": None,
                "matched_shoe_price": None,
            }

        try:
            catalog = await self._client.list_shoes()
        except BackendUnavailableError:
            dispatcher.utter_message(response="utter_backend_unavailable")
            return {
                "shoe_model": None,
                "matched_shoe_id": None,
                "matched_shoe_price": None,
            }

        canonical_names = sorted({str(item["name"]) for item in catalog if "name" in item})
        matched_name = next(
            (name for name in canonical_names if name.lower() == raw_model.lower()),
            None,
        )
        if matched_name is None:
            dispatcher.utter_message(response="utter_invalid_shoe_model")
            if canonical_names:
                models_text = ", ".join(canonical_names)
                dispatcher.utter_message(text=f"Available models: {models_text}.")
            return {
                "shoe_model": None,
                "matched_shoe_id": None,
                "matched_shoe_price": None,
            }

        return {"shoe_model": matched_name}

    async def validate_shoe_size(
        self,
        slot_value: Any,
        dispatcher: CollectingDispatcher,
        tracker: Tracker,
        domain: DomainDict,
    ) -> Dict[Text, Any]:
        """Verify size format and ensure the `(shoe_model, size)` SKU is in stock."""
        parsed_size = _parse_shoe_size(slot_value)
        if parsed_size is None:
            dispatcher.utter_message(response="utter_invalid_shoe_size")
            return {
                "shoe_size": None,
                "matched_shoe_id": None,
                "matched_shoe_price": None,
            }

        shoe_model = tracker.get_slot("shoe_model")
        if not shoe_model:
            return {"shoe_size": _format_size(parsed_size)}

        try:
            model_skus = await self._client.list_shoes(name=str(shoe_model))
        except BackendUnavailableError:
            dispatcher.utter_message(response="utter_backend_unavailable")
            return {
                "shoe_size": None,
                "matched_shoe_id": None,
                "matched_shoe_price": None,
            }

        matched_sku = next(
            (
                sku
                for sku in model_skus
                if str(sku.get("name", "")).lower() == str(shoe_model).lower()
                and float(sku.get("size", -1)) == parsed_size
            ),
            None,
        )
        if matched_sku is None or int(matched_sku.get("stock_quantity", 0)) <= 0:
            in_stock_sizes = sorted(
                float(sku["size"])
                for sku in model_skus
                if str(sku.get("name", "")).lower() == str(shoe_model).lower()
                and int(sku.get("stock_quantity", 0)) > 0
            )
            dispatcher.utter_message(response="utter_shoe_out_of_stock")
            if in_stock_sizes:
                sizes_text = ", ".join(_format_size(s) for s in in_stock_sizes)
                dispatcher.utter_message(
                    text=f"In-stock sizes for {shoe_model}: {sizes_text}."
                )
            return {
                "shoe_size": None,
                "matched_shoe_id": None,
                "matched_shoe_price": None,
            }

        return {
            "shoe_size": _format_size(parsed_size),
            "matched_shoe_id": matched_sku.get("id"),
            "matched_shoe_price": float(matched_sku.get("price", 0.0)),
        }

    async def validate_customer_name(
        self,
        slot_value: Any,
        dispatcher: CollectingDispatcher,
        tracker: Tracker,
        domain: DomainDict,
    ) -> Dict[Text, Any]:
        """Validate customer name length and alphabetic characters."""
        cleaned = str(slot_value or "").strip()
        if not _NAME_ALLOWED_PATTERN.match(cleaned) or not any(
            ch.isalpha() for ch in cleaned
        ):
            dispatcher.utter_message(response="utter_invalid_customer_name")
            return {"customer_name": None}
        return {"customer_name": cleaned}

    async def run(
        self,
        dispatcher: CollectingDispatcher,
        tracker: Tracker,
        domain: DomainDict,
    ) -> List[EventType]:
        """Set ``pending_confirmation='order'`` once all order slots are valid."""
        events = await super().run(dispatcher, tracker, domain)
        merged = _merged_slot_values(tracker, events)
        all_filled = all(
            merged.get(slot_name) not in (None, "")
            for slot_name in ("shoe_model", "shoe_size", "customer_name")
        )
        if all_filled and merged.get("matched_shoe_id") is not None:
            events.append(SlotSet("pending_confirmation", "order"))
        return events


class ActionCreateOrder(Action):
    """Creates a confirmed shoe order via the FastAPI backend."""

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
        return "action_create_order"

    async def run(
        self,
        dispatcher: CollectingDispatcher,
        tracker: Tracker,
        domain: DomainDict,
    ) -> List[EventType]:
        """Submit `POST /api/v1/orders`, utter outcome, and reset order slots."""
        shoe_model = tracker.get_slot("shoe_model")
        shoe_size = tracker.get_slot("shoe_size")
        customer_name = tracker.get_slot("customer_name")
        parsed_size = _parse_shoe_size(shoe_size)

        if not shoe_model or parsed_size is None or not customer_name:
            dispatcher.utter_message(response="utter_order_failed")
            return _reset_order_slots()

        try:
            order = await self._client.create_order(
                shoe_model=str(shoe_model),
                size=parsed_size,
                customer_name=str(customer_name),
            )
        except BackendAPIError as exc:
            logger.warning("Order creation rejected by backend: %s", exc.message)
            if exc.error_code == "OUT_OF_STOCK":
                dispatcher.utter_message(response="utter_shoe_out_of_stock")
            else:
                dispatcher.utter_message(response="utter_order_failed")
            return _reset_order_slots()
        except BackendUnavailableError:
            dispatcher.utter_message(response="utter_backend_unavailable")
            return [SlotSet("pending_confirmation", "none")]

        order_code = str(order.get("order_code", ""))
        dispatcher.utter_message(
            response="utter_order_created",
            last_order_code=order_code,
        )
        return [SlotSet("last_order_code", order_code), *_reset_order_slots()]


class ActionResetOrderSlots(Action):
    """Clears order workflow slots and resets pending confirmation."""

    def name(self) -> Text:
        """Return the Rasa action name."""
        return "action_reset_order_slots"

    async def run(
        self,
        dispatcher: CollectingDispatcher,
        tracker: Tracker,
        domain: DomainDict,
    ) -> List[EventType]:
        """Return SlotSet events resetting the order workflow state."""
        return _reset_order_slots()
