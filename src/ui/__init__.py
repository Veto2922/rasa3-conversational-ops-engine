"""Gradio chat UI package for the Shoes Order & Return Assistant."""

from src.ui.gradio_app import (
    DEFAULT_EXAMPLE_PROMPTS,
    ChatAPIClient,
    ChatAPIError,
    ChatSessionController,
    build_gradio_app,
    format_bot_messages,
    generate_sender_id,
    main,
)

__all__ = [
    "DEFAULT_EXAMPLE_PROMPTS",
    "ChatAPIClient",
    "ChatAPIError",
    "ChatSessionController",
    "build_gradio_app",
    "format_bot_messages",
    "generate_sender_id",
    "main",
]
