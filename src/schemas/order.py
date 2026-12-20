"""Pydantic v1 request and response schemas for shoe catalog and orders."""

from __future__ import annotations

import re
from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, Field, validator

ORDER_CODE_PATTERN = re.compile(r"^ORD-\d{4,}$")


def normalize_order_code(value: str) -> str:
    """
    Trim, uppercase, and validate a public order code (``ORD-XXXX``).

    Args:
        value: Raw order code string from request body or path parameter.

    Returns:
        Normalized uppercase order code.

    Raises:
        ValueError: If the value does not match ``^ORD-\\d{4,}$``.
    """
    if not isinstance(value, str):
        raise ValueError("Order code must be a string.")  # noqa: TRY004 - Pydantic validator contract
    normalized = value.strip().upper()
    if not ORDER_CODE_PATTERN.match(normalized):
        raise ValueError("Order code must match format 'ORD-XXXX'.")
    return normalized


class ShoeResponse(BaseModel):
    """Serialized shoe catalog SKU."""

    id: int
    name: str
    size: float
    price: float
    stock_quantity: int

    class Config:
        """Enable ORM attribute loading in Pydantic v1."""

        orm_mode = True

    @validator("size", "price")
    @classmethod
    def round_numeric_fields(cls, value: float) -> float:
        """Round numeric values to 2 decimals for stable JSON output."""
        return round(float(value), 2)


class ShoeListResponse(BaseModel):
    """Paginated-ready wrapper for catalog shoe listings."""

    items: List[ShoeResponse]
    total: int = Field(..., ge=0)


class OrderCreateRequest(BaseModel):
    """Request payload for ``POST /api/v1/orders``."""

    shoe_model: str = Field(..., min_length=1, max_length=120)
    size: float = Field(..., gt=0.0, le=50.0)
    customer_name: str = Field(..., min_length=2, max_length=80)

    @validator("shoe_model", "customer_name", pre=True)
    @classmethod
    def strip_text_fields(cls, value: object) -> object:
        """Trim surrounding whitespace before length validation."""
        if isinstance(value, str):
            return value.strip()
        return value


class OrderResponse(BaseModel):
    """Response payload for order creation and lookup endpoints."""

    order_code: str
    customer_name: str
    shoe_id: int
    shoe_model: str
    size: float
    status: str
    total_price: float
    eligible_for_return: bool
    ineligibility_reason: Optional[str] = None
    created_at: datetime

    class Config:
        """Enable ORM attribute loading in Pydantic v1."""

        orm_mode = True

    @validator("size", "total_price")
    @classmethod
    def round_numeric_fields(cls, value: float) -> float:
        """Round numeric values to 2 decimals for stable JSON output."""
        return round(float(value), 2)
