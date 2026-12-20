"""Unit tests for Rasa SDK custom actions and form validators."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Dict, List, Optional
from unittest.mock import AsyncMock, MagicMock

from rasa_sdk import Tracker
from rasa_sdk.executor import CollectingDispatcher

# Load custom actions from `<repo>/rasa/actions` without shadowing the
# installed `rasa` package in site-packages.
_RASA_DIR = str(Path(__file__).resolve().parent.parent / "rasa")
if _RASA_DIR not in sys.path:
    sys.path.insert(0, _RASA_DIR)

from actions.actions import (
    ActionCreateOrder,
    ActionCreateReturn,
    ActionResetOrderSlots,
    ActionResetReturnSlots,
    ValidateOrderForm,
    ValidateReturnForm,
)
from actions.backend_client import (
    BackendAPIError,
    BackendUnavailableError,
)


def _drive(coro):
    """Run an AsyncMock-backed coroutine without requiring an OS socket loop."""
    try:
        coro.send(None)
    except StopIteration as exc:
        return exc.value
    raise AssertionError("Coroutine yielded an unfinished awaitable.")


def _make_tracker(
    slots: Optional[Dict[str, Any]] = None,
    *,
    active_loop: Optional[str] = None,
    requested_slot: Optional[str] = None,
) -> Tracker:
    """Build a minimal Rasa SDK Tracker for unit testing."""
    slot_map = dict(slots or {})
    if requested_slot is not None:
        slot_map["requested_slot"] = requested_slot
    active_loop_dict = {"name": active_loop} if active_loop else {}
    return Tracker(
        sender_id="test-user",
        slots=slot_map,
        latest_message={"text": "", "intent": {"name": "inform", "confidence": 1.0}},
        events=[],
        paused=False,
        followup_action=None,
        active_loop=active_loop_dict,
        latest_action_name=None,
    )


def _slot_value(events: List[Dict[str, Any]], name: str) -> Any:
    """Return the latest SlotSet value for ``name`` from action events."""
    for event in reversed(events):
        if event.get("event") == "slot" and event.get("name") == name:
            return event.get("value")
    return "__MISSING__"


def _templates(dispatcher: CollectingDispatcher) -> List[str]:
    """Return response template names dispatched during an action call."""
    return [msg["template"] for msg in dispatcher.messages if "template" in msg]


def _make_domain() -> Dict[str, Any]:
    """Return minimal domain dict required by FormValidationAction."""
    return {
        "forms": {
            "order_form": {
                "required_slots": ["shoe_model", "shoe_size", "customer_name"],
            },
            "return_form": {
                "required_slots": ["order_code", "return_reason"],
            },
        }
    }


SAMPLE_CATALOG = [
    {
        "id": 1,
        "name": "Air Runner Pro",
        "size": 42.0,
        "price": 120.0,
        "stock_quantity": 5,
    },
    {
        "id": 2,
        "name": "Air Runner Pro",
        "size": 43.0,
        "price": 120.0,
        "stock_quantity": 0,
    },
    {
        "id": 3,
        "name": "Classic Street",
        "size": 40.0,
        "price": 95.0,
        "stock_quantity": 3,
    },
]


def test_validate_order_form_shoe_model_valid_and_invalid() -> None:
    """Valid model matches canonically; unknown model utters catalog hint."""
    client = MagicMock()
    client.list_shoes = AsyncMock(return_value=SAMPLE_CATALOG)
    validator = ValidateOrderForm(backend_client=client)
    dispatcher = CollectingDispatcher()
    tracker = _make_tracker(active_loop="order_form", requested_slot="shoe_model")

    valid = _drive(
        validator.validate_shoe_model(
            "air runner pro", dispatcher, tracker, _make_domain()
        )
    )
    assert valid == {"shoe_model": "Air Runner Pro"}

    invalid_disp = CollectingDispatcher()
    invalid = _drive(
        validator.validate_shoe_model(
            "Mystery Shoe", invalid_disp, tracker, _make_domain()
        )
    )
    assert invalid["shoe_model"] is None
    assert "utter_invalid_shoe_model" in _templates(invalid_disp)
    assert any("Air Runner Pro" in (m.get("text") or "") for m in invalid_disp.messages)


def test_validate_order_form_size_stock_and_format() -> None:
    """Size validator checks format, stock availability, and sets matched SKU."""
    client = MagicMock()
    client.list_shoes = AsyncMock(return_value=SAMPLE_CATALOG)
    validator = ValidateOrderForm(backend_client=client)
    tracker = _make_tracker(
        slots={"shoe_model": "Air Runner Pro"},
        active_loop="order_form",
        requested_slot="shoe_size",
    )

    ok_disp = CollectingDispatcher()
    ok = _drive(
        validator.validate_shoe_size("size 42", ok_disp, tracker, _make_domain())
    )
    assert ok == {
        "shoe_size": "42",
        "matched_shoe_id": 1,
        "matched_shoe_price": 120.0,
    }

    oos_disp = CollectingDispatcher()
    oos = _drive(validator.validate_shoe_size("43", oos_disp, tracker, _make_domain()))
    assert oos["shoe_size"] is None
    assert "utter_shoe_out_of_stock" in _templates(oos_disp)
    assert any("42" in (m.get("text") or "") for m in oos_disp.messages)

    bad_disp = CollectingDispatcher()
    bad = _drive(
        validator.validate_shoe_size("large", bad_disp, tracker, _make_domain())
    )
    assert bad["shoe_size"] is None
    assert "utter_invalid_shoe_size" in _templates(bad_disp)


def test_validate_order_form_customer_name_and_backend_outage() -> None:
    """Customer name rejects digits-only/short input; outage utters unavailable."""
    client = MagicMock()
    client.list_shoes = AsyncMock(side_effect=BackendUnavailableError("down"))
    validator = ValidateOrderForm(backend_client=client)
    tracker = _make_tracker(active_loop="order_form")

    bad_disp = CollectingDispatcher()
    assert _drive(
        validator.validate_customer_name("123", bad_disp, tracker, _make_domain())
    ) == {"customer_name": None}
    assert "utter_invalid_customer_name" in _templates(bad_disp)

    good_disp = CollectingDispatcher()
    assert _drive(
        validator.validate_customer_name(
            "  Alice Smith  ", good_disp, tracker, _make_domain()
        )
    ) == {"customer_name": "Alice Smith"}

    outage_disp = CollectingDispatcher()
    assert (
        _drive(
            validator.validate_shoe_model(
                "Air Runner Pro", outage_disp, tracker, _make_domain()
            )
        )["shoe_model"]
        is None
    )
    assert "utter_backend_unavailable" in _templates(outage_disp)


def test_validate_order_form_sets_pending_confirmation_when_complete() -> None:
    """Completing all 3 slots sets pending_confirmation='order'."""
    client = MagicMock()
    client.list_shoes = AsyncMock(return_value=SAMPLE_CATALOG)
    validator = ValidateOrderForm(backend_client=client)
    tracker = _make_tracker(
        slots={
            "shoe_model": "Air Runner Pro",
            "shoe_size": "42",
            "customer_name": "Alice Smith",
            "matched_shoe_id": 1,
            "matched_shoe_price": 120.0,
        },
        active_loop="order_form",
    )
    dispatcher = CollectingDispatcher()

    events = _drive(validator.run(dispatcher, tracker, _make_domain()))
    assert _slot_value(events, "pending_confirmation") == "order"


def test_action_create_order_success_and_errors() -> None:
    """ActionCreateOrder handles success, OUT_OF_STOCK, and backend outage."""
    client = MagicMock()
    action = ActionCreateOrder(backend_client=client)
    tracker = _make_tracker(
        slots={
            "shoe_model": "Air Runner Pro",
            "shoe_size": "42",
            "customer_name": "Alice Smith",
            "pending_confirmation": "order",
        }
    )

    client.create_order = AsyncMock(return_value={"order_code": "ORD-1004"})
    ok_disp = CollectingDispatcher()
    events = _drive(action.run(ok_disp, tracker, _make_domain()))
    assert "utter_order_created" in _templates(ok_disp)
    assert _slot_value(events, "last_order_code") == "ORD-1004"
    assert _slot_value(events, "shoe_model") is None
    assert _slot_value(events, "pending_confirmation") == "none"

    client.create_order = AsyncMock(
        side_effect=BackendAPIError(
            "Out of stock", status_code=409, error_code="OUT_OF_STOCK"
        )
    )
    oos_disp = CollectingDispatcher()
    oos_events = _drive(action.run(oos_disp, tracker, _make_domain()))
    assert "utter_shoe_out_of_stock" in _templates(oos_disp)
    assert _slot_value(oos_events, "pending_confirmation") == "none"

    client.create_order = AsyncMock(side_effect=BackendUnavailableError("timeout"))
    down_disp = CollectingDispatcher()
    down_events = _drive(action.run(down_disp, tracker, _make_domain()))
    assert "utter_backend_unavailable" in _templates(down_disp)
    assert _slot_value(down_events, "pending_confirmation") == "none"


def test_action_reset_order_slots() -> None:
    """ActionResetOrderSlots clears all order workflow slots."""
    events = _drive(
        ActionResetOrderSlots().run(
            CollectingDispatcher(), _make_tracker(), _make_domain()
        )
    )
    assert _slot_value(events, "shoe_model") is None
    assert _slot_value(events, "shoe_size") is None
    assert _slot_value(events, "customer_name") is None
    assert _slot_value(events, "matched_shoe_id") is None
    assert _slot_value(events, "pending_confirmation") == "none"


def test_validate_return_form_order_code_paths() -> None:
    """Return validator checks format, 404, eligibility, and backend outage."""
    client = MagicMock()
    validator = ValidateReturnForm(backend_client=client)
    tracker = _make_tracker(active_loop="return_form", requested_slot="order_code")

    bad_disp = CollectingDispatcher()
    assert _drive(
        validator.validate_order_code("12345", bad_disp, tracker, _make_domain())
    ) == {"order_code": None}
    assert "utter_invalid_order_code_format" in _templates(bad_disp)

    client.get_order = AsyncMock(
        side_effect=BackendAPIError(
            "Not found", status_code=404, error_code="ORDER_NOT_FOUND"
        )
    )
    missing_disp = CollectingDispatcher()
    assert _drive(
        validator.validate_order_code("ord-9999", missing_disp, tracker, _make_domain())
    ) == {"order_code": None}
    assert "utter_order_not_found" in _templates(missing_disp)

    client.get_order = AsyncMock(
        return_value={
            "order_code": "ORD-1003",
            "eligible_for_return": False,
            "ineligibility_reason": "Order status is 'returned'.",
        }
    )
    inelig_tracker = Tracker(
        sender_id="test-user",
        slots={"order_code": "ORD-1003", "requested_slot": "order_code"},
        latest_message={
            "text": "ORD-1003",
            "intent": {"name": "inform", "confidence": 1.0},
        },
        events=[{"event": "slot", "name": "order_code", "value": "ORD-1003"}],
        paused=False,
        followup_action=None,
        active_loop={"name": "return_form"},
        latest_action_name=None,
    )
    inelig_disp = CollectingDispatcher()
    inelig_events = _drive(validator.run(inelig_disp, inelig_tracker, _make_domain()))
    assert "utter_order_not_eligible" in _templates(inelig_disp)
    assert any(
        ev.get("event") == "active_loop" and ev.get("name") is None
        for ev in inelig_events
    )
    assert _slot_value(inelig_events, "order_code") is None
    assert _slot_value(inelig_events, "pending_confirmation") == "none"


def test_validate_return_form_sets_pending_confirmation_and_reason() -> None:
    """Valid reason and order code set pending_confirmation='return'."""
    client = MagicMock()
    validator = ValidateReturnForm(backend_client=client)
    tracker = _make_tracker(
        slots={"order_code": "ORD-1001", "return_reason": "The size is too small"},
        active_loop="return_form",
    )

    bad_disp = CollectingDispatcher()
    assert _drive(
        validator.validate_return_reason("no", bad_disp, tracker, _make_domain())
    ) == {"return_reason": None}
    assert "utter_invalid_return_reason" in _templates(bad_disp)

    events = _drive(validator.run(CollectingDispatcher(), tracker, _make_domain()))
    assert _slot_value(events, "pending_confirmation") == "return"


def test_action_create_return_success_and_errors() -> None:
    """ActionCreateReturn handles success, duplicate conflict, and outage."""
    client = MagicMock()
    action = ActionCreateReturn(backend_client=client)
    tracker = _make_tracker(
        slots={
            "order_code": "ORD-1001",
            "return_reason": "The size is too small",
            "pending_confirmation": "return",
        }
    )

    client.create_return = AsyncMock(return_value={"return_code": "RET-2001"})
    ok_disp = CollectingDispatcher()
    events = _drive(action.run(ok_disp, tracker, _make_domain()))
    assert "utter_return_created" in _templates(ok_disp)
    assert _slot_value(events, "last_return_code") == "RET-2001"
    assert _slot_value(events, "order_code") is None
    assert _slot_value(events, "pending_confirmation") == "none"

    client.create_return = AsyncMock(
        side_effect=BackendAPIError(
            "Duplicate", status_code=409, error_code="DUPLICATE_RETURN"
        )
    )
    dup_disp = CollectingDispatcher()
    dup_events = _drive(action.run(dup_disp, tracker, _make_domain()))
    assert "utter_order_not_eligible" in _templates(dup_disp)
    assert _slot_value(dup_events, "pending_confirmation") == "none"

    client.create_return = AsyncMock(side_effect=BackendUnavailableError("down"))
    down_disp = CollectingDispatcher()
    down_events = _drive(action.run(down_disp, tracker, _make_domain()))
    assert "utter_backend_unavailable" in _templates(down_disp)
    assert _slot_value(down_events, "pending_confirmation") == "none"


def test_action_reset_return_slots() -> None:
    """ActionResetReturnSlots clears all return workflow slots."""
    events = _drive(
        ActionResetReturnSlots().run(
            CollectingDispatcher(), _make_tracker(), _make_domain()
        )
    )
    assert _slot_value(events, "order_code") is None
    assert _slot_value(events, "return_reason") is None
    assert _slot_value(events, "pending_confirmation") == "none"
