"""Unit tests for the minimal Gradio chat UI and API client."""

from __future__ import annotations

import json
from typing import Any
from unittest.mock import MagicMock

import httpx
import pytest

from src.core.config import Settings
from src.ui.gradio_app import (
    DEFAULT_EXAMPLE_PROMPTS,
    ChatAPIClient,
    ChatAPIError,
    ChatSessionController,
    build_gradio_app,
    format_bot_messages,
    generate_sender_id,
)


def _mock_client(handler) -> httpx.Client:
    """Create an httpx.Client backed by an in-memory MockTransport."""
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_format_bot_messages_renders_text_buttons_and_fallback() -> None:
    """format_bot_messages joins replies, formats buttons, and falls back when empty."""
    formatted = format_bot_messages(
        [
            {"text": "Hello! How can I help?", "buttons": []},
            {
                "text": "Please confirm your order.",
                "buttons": [
                    {"title": "Yes", "payload": "/affirm"},
                    {"title": "No", "payload": "/deny"},
                ],
            },
        ]
    )

    assert "Hello! How can I help?" in formatted
    assert "Please confirm your order.\n\nOptions: Yes, No" in formatted
    assert "didn't receive a response" in format_bot_messages([])


def test_chat_api_client_send_message_success() -> None:
    """ChatAPIClient posts sender_id/message to /api/v1/chat and returns text."""
    captured: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["body"] = json.loads(request.content.decode("utf-8"))
        return httpx.Response(
            200,
            json={
                "sender_id": "gradio-abc",
                "messages": [{"text": "Which shoe model?", "buttons": []}],
            },
        )

    with _mock_client(handler) as http_client:
        client = ChatAPIClient(
            chat_api_url="http://localhost:8000/api/v1/chat/",
            http_client=http_client,
        )
        reply = client.send_message("gradio-abc", "I want to buy shoes")

    assert captured["url"] == "http://localhost:8000/api/v1/chat"
    assert captured["body"] == {
        "sender_id": "gradio-abc",
        "message": "I want to buy shoes",
    }
    assert reply == "Which shoe model?"


def test_chat_api_client_surfaces_api_error_envelope_and_network_errors() -> None:
    """ChatAPIClient maps HTTP error envelopes, bad JSON, and ConnectError to ChatAPIError."""

    def error_envelope_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            503,
            json={
                "error": {
                    "code": "RASA_UNAVAILABLE",
                    "message": "The chat assistant is temporarily unavailable.",
                    "details": None,
                }
            },
        )

    with _mock_client(error_envelope_handler) as http_client:
        client = ChatAPIClient(
            chat_api_url="http://localhost:8000/api/v1/chat",
            http_client=http_client,
        )
        with pytest.raises(ChatAPIError, match="temporarily unavailable"):
            client.send_message("gradio-1", "hi")

    def bad_payload_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"unexpected": True})

    with _mock_client(bad_payload_handler) as http_client:
        client = ChatAPIClient(
            chat_api_url="http://localhost:8000/api/v1/chat",
            http_client=http_client,
        )
        with pytest.raises(ChatAPIError, match="unexpected response format"):
            client.send_message("gradio-1", "hi")

    def connect_error_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    with _mock_client(connect_error_handler) as http_client:
        client = ChatAPIClient(
            chat_api_url="http://localhost:8000/api/v1/chat",
            http_client=http_client,
        )
        with pytest.raises(ChatAPIError, match="Unable to reach the backend"):
            client.send_message("gradio-1", "hi")


def test_session_controller_handle_message_and_reset() -> None:
    """ChatSessionController handles turns, blank inputs, errors, and session resets."""
    fake_client = MagicMock()
    fake_client.send_message.return_value = "What shoe size would you like?"
    controller = ChatSessionController(fake_client)

    # Blank message is ignored without hitting backend.
    cleared, history, sender_id = controller.handle_message("   ", [], "sess-1")
    assert cleared == ""
    assert history == []
    assert sender_id == "sess-1"
    fake_client.send_message.assert_not_called()

    # Valid turn appends user + bot reply and clears input.
    cleared, history, sender_id = controller.handle_message(
        "  Air Runner Pro  ", [], "sess-1"
    )
    assert cleared == ""
    assert history == [["Air Runner Pro", "What shoe size would you like?"]]
    assert sender_id == "sess-1"
    fake_client.send_message.assert_called_once_with(
        sender_id="sess-1",
        message="Air Runner Pro",
    )

    # Backend errors render cleanly inside chat history instead of raising.
    fake_client.send_message.side_effect = ChatAPIError("Backend offline")
    _, error_history, _ = controller.handle_message("42", history, "sess-1")
    assert error_history[-1] == ["42", "Error: Backend offline"]

    # Reset clears history/input and rotates sender_id.
    reset_history, reset_input, new_sender_id = controller.reset_session()
    assert reset_history == []
    assert reset_input == ""
    assert new_sender_id.startswith("gradio-")
    assert new_sender_id != "sess-1"


def test_build_gradio_app_constructs_blocks_with_examples_and_reset(
    test_settings: Settings,
) -> None:
    """build_gradio_app creates a Gradio Blocks app with chatbot, examples, and reset."""
    import gradio as gr

    fake_client = MagicMock()
    demo = build_gradio_app(settings=test_settings, chat_client=fake_client)

    assert isinstance(demo, gr.Blocks)
    assert demo.title == test_settings.app_name
    assert generate_sender_id().startswith("gradio-")
    assert len(DEFAULT_EXAMPLE_PROMPTS) >= 4
