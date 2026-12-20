"""Proxy service forwarding chat messages to the Rasa REST webhook."""

from __future__ import annotations

from typing import Any, List

import httpx

from src.core.exceptions import ChatServiceUnavailableError
from src.core.logging import get_logger
from src.schemas.chat import ChatButton, ChatMessage, ChatRequest, ChatResponse

logger = get_logger(__name__)


def _parse_rasa_messages(raw_payload: Any) -> List[ChatMessage]:
    """Normalize Rasa REST webhook JSON items into ``ChatMessage`` objects."""
    if not isinstance(raw_payload, list):
        raise ChatServiceUnavailableError(
            "Received an unexpected response format from the Rasa server."
        )

    messages: List[ChatMessage] = []
    for item in raw_payload:
        if not isinstance(item, dict):
            continue
        raw_buttons = item.get("buttons") or []
        buttons = [
            ChatButton(
                title=str(btn.get("title", "")),
                payload=str(btn.get("payload", "")),
            )
            for btn in raw_buttons
            if isinstance(btn, dict)
        ]
        text = str(item.get("text", "")).strip()
        if text or buttons:
            messages.append(ChatMessage(text=text, buttons=buttons))

    return messages


class ChatService:
    """Thin async client bridging FastAPI ``/api/v1/chat`` to Rasa REST."""

    def __init__(
        self,
        http_client: httpx.AsyncClient,
        rasa_webhook_url: str,
        timeout_seconds: float = 15.0,
    ) -> None:
        """
        Initialize the chat proxy service with an injected HTTP client.

        Args:
            http_client: Shared or per-request ``httpx.AsyncClient``.
            rasa_webhook_url: Full Rasa REST channel webhook URL.
            timeout_seconds: Per-request timeout in seconds.
        """
        self._http_client = http_client
        self._rasa_webhook_url = rasa_webhook_url
        self._timeout_seconds = timeout_seconds

    async def send_message(self, payload: ChatRequest) -> ChatResponse:
        """
        Forward a user message to Rasa and return normalized bot responses.

        Args:
            payload: Validated chat request containing ``sender_id`` and ``message``.

        Returns:
            ``ChatResponse`` containing ordered bot messages and buttons.

        Raises:
            ChatServiceUnavailableError: If Rasa is unreachable, times out, or
                returns a non-success / malformed response.
        """
        request_body = {
            "sender": payload.sender_id,
            "message": payload.message,
        }
        try:
            response = await self._http_client.post(
                self._rasa_webhook_url,
                json=request_body,
                timeout=self._timeout_seconds,
            )
            response.raise_for_status()
            raw_payload = response.json()
        except httpx.HTTPError as exc:
            logger.bind(
                sender_id=payload.sender_id,
                rasa_url=self._rasa_webhook_url,
            ).warning("Failed to communicate with Rasa server: {}", exc)
            raise ChatServiceUnavailableError(
                "The chat assistant is temporarily unavailable. Please try again."
            ) from exc
        except ValueError as exc:
            logger.bind(
                sender_id=payload.sender_id,
                rasa_url=self._rasa_webhook_url,
            ).warning("Rasa returned invalid JSON: {}", exc)
            raise ChatServiceUnavailableError(
                "Received an invalid response from the chat assistant."
            ) from exc

        messages = _parse_rasa_messages(raw_payload)
        return ChatResponse(sender_id=payload.sender_id, messages=messages)
