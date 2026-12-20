"""Unit tests for Pydantic request/response schemas and code normalizers."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from src.database.models import Shoe
from src.schemas import (
    ChatRequest,
    OrderCreateRequest,
    ReturnCreateRequest,
    ShoeResponse,
    normalize_order_code,
    normalize_return_code,
)


def test_normalize_order_code_accepts_lowercase_and_whitespace() -> None:
    """Valid order codes are trimmed and uppercased."""
    assert normalize_order_code("  ord-1001  ") == "ORD-1001"
    assert normalize_order_code("ORD-12345") == "ORD-12345"


@pytest.mark.parametrize("raw_code", ["", "ORD-12", "1001", "RET-1001", "ORD-ABCD"])
def test_normalize_order_code_rejects_invalid_formats(raw_code: str) -> None:
    """Malformed order codes raise ValueError."""
    with pytest.raises(ValueError):
        normalize_order_code(raw_code)


def test_normalize_return_code_accepts_lowercase_and_whitespace() -> None:
    """Valid return codes are trimmed and uppercased."""
    assert normalize_return_code(" ret-2001 ") == "RET-2001"


@pytest.mark.parametrize("raw_code", ["", "RET-123", "ORD-2001", "RET-XXXX"])
def test_normalize_return_code_rejects_invalid_formats(raw_code: str) -> None:
    """Malformed return codes raise ValueError."""
    with pytest.raises(ValueError):
        normalize_return_code(raw_code)


def test_order_create_request_trims_and_validates() -> None:
    """Whitespace is stripped before enforcing field constraints."""
    payload = OrderCreateRequest(
        shoe_model="  Air Runner Pro  ",
        size=42.5,
        customer_name="  Alice Smith  ",
    )
    assert payload.shoe_model == "Air Runner Pro"
    assert payload.customer_name == "Alice Smith"


@pytest.mark.parametrize(
    ("shoe_model", "size", "customer_name"),
    [
        ("   ", 42.0, "Alice"),
        ("Air Runner Pro", 0.0, "Alice"),
        ("Air Runner Pro", 51.0, "Alice"),
        ("Air Runner Pro", 42.0, " A "),
    ],
)
def test_order_create_request_rejects_invalid_inputs(
    shoe_model: str,
    size: float,
    customer_name: str,
) -> None:
    """Invalid order creation fields fail validation."""
    with pytest.raises(ValidationError):
        OrderCreateRequest(
            shoe_model=shoe_model,
            size=size,
            customer_name=customer_name,
        )


def test_return_create_request_normalizes_and_validates() -> None:
    """Order code is uppercased and reason is trimmed."""
    payload = ReturnCreateRequest(order_code=" ord-1001 ", reason="  Too small  ")
    assert payload.order_code == "ORD-1001"
    assert payload.reason == "Too small"

    with pytest.raises(ValidationError):
        ReturnCreateRequest(order_code="ORD-1001", reason="no")


def test_chat_request_trims_and_rejects_blank_fields() -> None:
    """Blank sender IDs or messages are rejected."""
    payload = ChatRequest(sender_id="  user-1  ", message="  hi  ")
    assert payload.sender_id == "user-1"
    assert payload.message == "hi"

    with pytest.raises(ValidationError):
        ChatRequest(sender_id="   ", message="hi")


def test_shoe_response_from_orm_rounds_decimals(sample_shoe: Shoe) -> None:
    """ORM Decimal columns serialize cleanly as rounded floats."""
    response = ShoeResponse.from_orm(sample_shoe)
    assert response.size == 42.0
    assert response.price == 120.0
    assert response.stock_quantity == 5
