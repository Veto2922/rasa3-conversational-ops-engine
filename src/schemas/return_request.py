"""Pydantic v1 request and response schemas for return requests."""

from __future__ import annotations

import re
from datetime import datetime

from pydantic import BaseModel, Field, validator

from src.schemas.order import normalize_order_code

RETURN_CODE_PATTERN = re.compile(r"^RET-\d{4,}$")


def normalize_return_code(value: str) -> str:
    """
    Trim, uppercase, and validate a public return code (``RET-XXXX``).

    Args:
        value: Raw return code string from request body or path parameter.

    Returns:
        Normalized uppercase return code.

    Raises:
        ValueError: If the value does not match ``^RET-\\d{4,}$``.
    """
    if not isinstance(value, str):
        raise ValueError("Return code must be a string.")  # noqa: TRY004 - Pydantic validator contract
    normalized = value.strip().upper()
    if not RETURN_CODE_PATTERN.match(normalized):
        raise ValueError("Return code must match format 'RET-XXXX'.")
    return normalized


class ReturnCreateRequest(BaseModel):
    """Request payload for ``POST /api/v1/returns``."""

    order_code: str
    reason: str = Field(..., min_length=3, max_length=300)

    @validator("order_code")
    @classmethod
    def validate_order_code(cls, value: str) -> str:
        """Normalize and validate target order code format."""
        return normalize_order_code(value)

    @validator("reason", pre=True)
    @classmethod
    def strip_reason(cls, value: object) -> object:
        """Trim surrounding whitespace before length validation."""
        if isinstance(value, str):
            return value.strip()
        return value


class ReturnResponse(BaseModel):
    """Response payload for return request creation and lookup endpoints."""

    return_code: str
    order_code: str
    reason: str
    status: str
    created_at: datetime

    class Config:
        """Enable ORM attribute loading in Pydantic v1."""

        orm_mode = True
