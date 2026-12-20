"""Chat proxy router (`POST /api/v1/chat`)."""

from __future__ import annotations

import httpx
from fastapi import APIRouter, Depends

from src.core.config import Settings, get_settings
from src.routes.dependencies import get_http_client
from src.schemas.chat import ChatRequest, ChatResponse
from src.services.chat_service import ChatService

router = APIRouter(prefix="/chat", tags=["Chat"])


def get_chat_service(
    http_client: httpx.AsyncClient = Depends(get_http_client),
    settings: Settings = Depends(get_settings),
) -> ChatService:
    """Construct a ``ChatService`` wired to the shared HTTP client and settings."""
    return ChatService(
        http_client=http_client,
        rasa_webhook_url=settings.rasa_webhook_url,
        timeout_seconds=settings.rasa_timeout_seconds,
    )


@router.post("", response_model=ChatResponse)
async def send_chat_message(
    payload: ChatRequest,
    service: ChatService = Depends(get_chat_service),
) -> ChatResponse:
    """Forward a user message to the Rasa REST webhook and return bot replies."""
    return await service.send_message(payload)
