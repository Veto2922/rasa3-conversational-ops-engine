"""Pydantic v1 request and response schemas for the Rasa chat proxy."""

from __future__ import annotations

from typing import List

from pydantic import BaseModel, Field, validator


class ChatRequest(BaseModel):
    """Request payload for ``POST /api/v1/chat``."""

    sender_id: str = Field(..., min_length=1, max_length=100)
    message: str = Field(..., min_length=1, max_length=1000)

    @validator("sender_id", "message", pre=True)
    @classmethod
    def strip_text_fields(cls, value: object) -> object:
        """Trim surrounding whitespace before length validation."""
        if isinstance(value, str):
            return value.strip()
        return value


class ChatButton(BaseModel):
    """Quick-reply button metadata returned by Rasa."""

    title: str
    payload: str


class ChatMessage(BaseModel):
    """Normalized bot reply message returned to UI clients."""

    text: str
    buttons: List[ChatButton] = Field(default_factory=list)


class ChatResponse(BaseModel):
    """Response payload for ``POST /api/v1/chat``."""

    sender_id: str
    messages: List[ChatMessage]
