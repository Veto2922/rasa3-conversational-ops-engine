"""Minimal Gradio chat interface connected to FastAPI ``POST /api/v1/chat``.

Run locally with:
    python -m src.ui.gradio_app
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING, Any, Protocol

import httpx

from src.core.config import Settings, get_settings
from src.core.logging import configure_logging, get_logger

if TYPE_CHECKING:
    import gradio as gr

logger = get_logger(__name__)

DEFAULT_EXAMPLE_PROMPTS: tuple[str, ...] = (
    "Hi, what can you help me with?",
    "I want to order Air Runner Pro in size 42 for Alice Smith",
    "I'd like to buy Classic Street",
    "I want to return order ORD-1001 because the size is too small",
    "Request a return for ORD-1002",
)

_EMPTY_REPLY_FALLBACK = (
    "I didn't receive a response from the assistant. Please try again."
)


class ChatAPIError(Exception):
    """Raised when the backend chat API fails or returns an invalid response."""


class ChatClientProtocol(Protocol):
    """Structural interface for sending chat messages to the backend API."""

    def send_message(self, sender_id: str, message: str) -> str:
        """Send a user turn for ``sender_id`` and return formatted assistant text."""
        ...


def generate_sender_id() -> str:
    """Create a unique conversation tracker ID for a Gradio chat session."""
    return f"gradio-{uuid.uuid4().hex[:12]}"


def format_bot_messages(messages: Sequence[Mapping[str, Any]]) -> str:
    """
    Format normalized ``ChatMessage`` payloads into readable assistant text.

    Args:
        messages: Sequence of message dictionaries from ``POST /api/v1/chat``.

    Returns:
        Combined assistant reply string, or a fallback notice when empty.
    """
    rendered_parts: list[str] = []

    for item in messages:
        if not isinstance(item, Mapping):
            continue
        text = str(item.get("text") or "").strip()
        raw_buttons = item.get("buttons") or []
        button_titles = [
            str(btn.get("title", "")).strip()
            for btn in raw_buttons
            if isinstance(btn, Mapping) and str(btn.get("title", "")).strip()
        ]

        if text and button_titles:
            options = ", ".join(button_titles)
            rendered_parts.append(f"{text}\n\nOptions: {options}")
        elif text:
            rendered_parts.append(text)
        elif button_titles:
            rendered_parts.append(f"Options: {', '.join(button_titles)}")

    return "\n\n".join(rendered_parts) if rendered_parts else _EMPTY_REPLY_FALLBACK


def _extract_error_message(response: httpx.Response) -> str:
    """Extract an actionable error message from a FastAPI error envelope."""
    try:
        payload = response.json()
    except ValueError:
        return f"Chat service returned HTTP {response.status_code}."

    if isinstance(payload, Mapping):
        error_block = payload.get("error")
        if isinstance(error_block, Mapping) and error_block.get("message"):
            return str(error_block["message"])

    return f"Chat service returned HTTP {response.status_code}."


class ChatAPIClient:
    """Synchronous HTTP client calling FastAPI ``POST /api/v1/chat``."""

    def __init__(
        self,
        chat_api_url: str,
        timeout_seconds: float = 20.0,
        http_client: httpx.Client | None = None,
    ) -> None:
        """
        Initialize the Gradio chat API client.

        Args:
            chat_api_url: Full URL of the backend ``/api/v1/chat`` endpoint.
            timeout_seconds: Request timeout in seconds.
            http_client: Optional injected ``httpx.Client`` for testing/reuse.
        """
        self._chat_api_url = chat_api_url.strip().rstrip("/")
        self._timeout_seconds = timeout_seconds
        self._http_client = http_client

    def _post_payload(self, payload: Mapping[str, str]) -> httpx.Response:
        """Execute the HTTP POST request using either the injected or ephemeral client."""
        if self._http_client is not None:
            return self._http_client.post(
                self._chat_api_url,
                json=payload,
                timeout=self._timeout_seconds,
            )

        with httpx.Client(timeout=self._timeout_seconds) as client:
            return client.post(self._chat_api_url, json=payload)

    def send_message(self, sender_id: str, message: str) -> str:
        """
        Forward a user message to ``POST /api/v1/chat`` and format the reply.

        Args:
            sender_id: Active Rasa conversation tracker identifier.
            message: User chat message text.

        Returns:
            Formatted assistant reply text.

        Raises:
            ChatAPIError: If the backend is unreachable, returns an HTTP error,
                or produces a malformed JSON payload.
        """
        payload = {"sender_id": sender_id, "message": message}
        try:
            response = self._post_payload(payload)
            response.raise_for_status()
            data = response.json()
        except httpx.HTTPStatusError as exc:
            detail = _extract_error_message(exc.response)
            logger.bind(
                sender_id=sender_id,
                status_code=exc.response.status_code,
            ).warning("Chat API HTTP error: {}", detail)
            raise ChatAPIError(detail) from exc
        except httpx.RequestError as exc:
            logger.bind(
                sender_id=sender_id,
                api_url=self._chat_api_url,
            ).warning("Failed to reach chat API: {}", exc)
            raise ChatAPIError(
                "Unable to reach the backend chat service. "
                "Please ensure the FastAPI server is running and try again."
            ) from exc
        except ValueError as exc:
            logger.bind(sender_id=sender_id).warning(
                "Chat API returned invalid JSON: {}", exc
            )
            raise ChatAPIError(
                "Received an invalid response from the chat service."
            ) from exc

        if not isinstance(data, Mapping) or not isinstance(
            data.get("messages"), list
        ):
            raise ChatAPIError(
                "Received an unexpected response format from the chat service."
            )

        return format_bot_messages(data["messages"])


class ChatSessionController:
    """Coordinates Gradio chat turns and session resets."""

    def __init__(self, chat_client: ChatClientProtocol) -> None:
        """
        Initialize the session controller with an injected chat API client.

        Args:
            chat_client: Client implementing ``send_message(sender_id, message)``.
        """
        self._chat_client = chat_client

    def handle_message(
        self,
        user_message: str | None,
        history: list[list[str | None]] | None,
        sender_id: str | None,
    ) -> tuple[str, list[list[str | None]], str]:
        """
        Process one user turn and return updated Gradio component state.

        Args:
            user_message: Raw input text from the Gradio textbox.
            history: Existing ``[[user, bot], ...]`` conversation pairs.
            sender_id: Current Rasa session ID stored in ``gr.State``.

        Returns:
            Tuple of ``(cleared_input, updated_history, active_sender_id)``.
        """
        updated_history: list[list[str | None]] = [list(pair) for pair in (history or [])]
        active_sender_id = (sender_id or "").strip() or generate_sender_id()
        cleaned_message = (user_message or "").strip()

        if not cleaned_message:
            return "", updated_history, active_sender_id

        try:
            bot_reply = self._chat_client.send_message(
                sender_id=active_sender_id,
                message=cleaned_message,
            )
        except ChatAPIError as exc:
            bot_reply = f"Error: {exc}"

        updated_history.append([cleaned_message, bot_reply])
        return "", updated_history, active_sender_id

    def reset_session(self) -> tuple[list[list[str | None]], str, str]:
        """
        Clear chat history, clear input text, and rotate the Rasa sender ID.

        Returns:
            Tuple of ``(empty_history, empty_input, fresh_sender_id)``.
        """
        fresh_sender_id = generate_sender_id()
        logger.bind(sender_id=fresh_sender_id).info("Started fresh Gradio chat session")
        return [], "", fresh_sender_id


def build_gradio_app(
    settings: Settings | None = None,
    chat_client: ChatClientProtocol | None = None,
    examples: Sequence[str] = DEFAULT_EXAMPLE_PROMPTS,
) -> gr.Blocks:
    """
    Construct the minimal Gradio Blocks UI for shoe orders and returns.

    Args:
        settings: Optional application settings override.
        chat_client: Optional injected chat client (defaults to ``ChatAPIClient``).
        examples: Example prompts displayed under the chat input.

    Returns:
        Configured ``gr.Blocks`` application ready to launch or mount.
    """
    import gradio as gr

    resolved_settings = settings or get_settings()
    resolved_client = chat_client or ChatAPIClient(
        chat_api_url=resolved_settings.ui_api_url,
        timeout_seconds=resolved_settings.rasa_timeout_seconds + 5.0,
    )
    controller = ChatSessionController(resolved_client)

    with gr.Blocks(title=resolved_settings.app_name) as demo:
        gr.Markdown(
            f"# {resolved_settings.app_name}\n"
            "Chat with the Rasa assistant to **place a shoe order** "
            "(e.g., *Air Runner Pro*, *Classic Street*, *Trail Blazer X*, *Urban Glide*) "
            "or **request a return** (e.g., `ORD-1001`)."
        )

        sender_state = gr.State(value=generate_sender_id)
        chatbot = gr.Chatbot(label="Conversation", height=440)

        with gr.Row():
            message_input = gr.Textbox(
                placeholder="Type a message (e.g., I want to order Air Runner Pro in size 42)...",
                show_label=False,
                scale=6,
                autofocus=True,
            )
            send_button = gr.Button("Send", variant="primary", scale=1)
            reset_button = gr.Button("Reset Session", variant="secondary", scale=1)

        gr.Examples(
            examples=[[prompt] for prompt in examples],
            inputs=[message_input],
            label="Example Order & Return Prompts",
        )

        submit_inputs = [message_input, chatbot, sender_state]
        submit_outputs = [message_input, chatbot, sender_state]

        message_input.submit(
            fn=controller.handle_message,
            inputs=submit_inputs,
            outputs=submit_outputs,
        )
        send_button.click(
            fn=controller.handle_message,
            inputs=submit_inputs,
            outputs=submit_outputs,
        )
        reset_button.click(
            fn=controller.reset_session,
            inputs=None,
            outputs=[chatbot, message_input, sender_state],
            queue=False,
        )

    return demo


def main() -> None:
    """Configure logging and launch the Gradio chat interface."""
    settings = get_settings()
    configure_logging(
        level=settings.log_level,
        log_format=settings.log_format,
        service_name="ui",
        log_dir=settings.log_dir,
        rotation=settings.log_rotation,
        retention=settings.log_retention,
    )
    logger.bind(
        ui_host=settings.ui_host,
        ui_port=settings.ui_port,
        ui_api_url=settings.ui_api_url,
    ).info("Launching Gradio UI")
    demo = build_gradio_app(settings=settings)
    demo.launch(
        server_name=settings.ui_host,
        server_port=settings.ui_port,
    )


if __name__ == "__main__":
    main()
