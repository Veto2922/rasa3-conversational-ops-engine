"""Application configuration backed by Pydantic v1 BaseSettings."""

from functools import lru_cache
from typing import Literal

from pydantic import BaseSettings, Field, validator


class Settings(BaseSettings):
    """Centralized, validated runtime settings loaded from environment / `.env`."""

    class Config:
        """Pydantic v1 settings configuration."""

        env_file = ".env"
        env_file_encoding = "utf-8"
        case_sensitive = False
        extra = "ignore"

    # Application
    app_name: str = "Shoes Order & Return Assistant"
    app_env: Literal["development", "staging", "production", "test"] = "development"
    app_version: str = "0.1.0"
    debug: bool = False
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    log_format: Literal["console", "json"] = "console"
    log_dir: str = "logs"
    log_rotation: str = "10 MB"
    log_retention: str = "14 days"

    # API
    api_v1_prefix: str = "/api/v1"
    backend_host: str = "0.0.0.0"
    backend_port: int = Field(default=8000, ge=1, le=65535)
    backend_base_url: str = "http://localhost:8000"
    backend_api_timeout_seconds: float = Field(default=10.0, gt=0.0)

    # Database
    database_url: str = (
        "postgresql+psycopg2://postgres:change_me@localhost:5432/shoes_ops"
    )

    # Rasa integration
    rasa_url: str = "http://localhost:5005"
    rasa_timeout_seconds: float = Field(default=15.0, gt=0.0)
    rasa_action_endpoint_url: str = "http://localhost:5055/webhook"

    # Gradio UI
    ui_host: str = "0.0.0.0"
    ui_port: int = Field(default=7860, ge=1, le=65535)
    ui_api_url: str = "http://localhost:8000/api/v1/chat"

    @validator("api_v1_prefix")
    @classmethod
    def validate_api_prefix(cls, value: str) -> str:
        """Ensure the API prefix starts with `/` and has no trailing slash."""
        cleaned = value.strip()
        if not cleaned.startswith("/"):
            raise ValueError("api_v1_prefix must start with '/'.")
        return cleaned.rstrip("/") or "/"

    @validator("rasa_url", "backend_base_url", "ui_api_url", "rasa_action_endpoint_url")
    @classmethod
    def strip_trailing_slash(cls, value: str) -> str:
        """Normalize URLs by trimming whitespace and trailing slashes."""
        cleaned = value.strip().rstrip("/")
        if not cleaned.startswith(("http://", "https://")):
            raise ValueError("URL setting must start with 'http://' or 'https://'.")
        return cleaned

    @property
    def rasa_webhook_url(self) -> str:
        """Return the full Rasa REST channel webhook URL."""
        return f"{self.rasa_url}/webhooks/rest/webhook"

    @property
    def is_production(self) -> bool:
        """Return True when running in production mode."""
        return self.app_env == "production"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return a cached Settings instance for dependency injection."""
    return Settings()
