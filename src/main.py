"""FastAPI application factory and ASGI entry point."""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import AsyncIterator, Optional

import httpx
from fastapi import FastAPI

from src.core.config import Settings, get_settings
from src.core.exceptions import register_exception_handlers
from src.core.logging import configure_logging, get_logger
from src.database.session import get_engine
from src.routes import chat_router, health_router, orders_router, returns_router

logger = get_logger(__name__)


def _build_lifespan(settings: Settings):
    """Create a FastAPI lifespan context manager bound to ``settings``."""

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if settings.app_env != "test":
            configure_logging(
                level=settings.log_level,
                log_format=settings.log_format,
                service_name="backend",
                log_dir=settings.log_dir,
                rotation=settings.log_rotation,
                retention=settings.log_retention,
            )

        app.state.http_client = httpx.AsyncClient(
            timeout=settings.rasa_timeout_seconds
        )
        logger.info(
            "Starting {} v{} (env={})",
            settings.app_name,
            settings.app_version,
            settings.app_env,
        )
        try:
            yield
        finally:
            await app.state.http_client.aclose()
            if get_engine.cache_info().currsize > 0:
                await get_engine().dispose()
            logger.info("Shutdown complete for {}", settings.app_name)

    return lifespan


def create_app(settings: Optional[Settings] = None) -> FastAPI:
    """
    Build and configure the FastAPI application instance.

    Args:
        settings: Optional settings override (useful in tests).

    Returns:
        Configured ``FastAPI`` application with routers and error handlers.
    """
    resolved_settings = settings or get_settings()
    application = FastAPI(
        title=resolved_settings.app_name,
        version=resolved_settings.app_version,
        debug=resolved_settings.debug,
        lifespan=_build_lifespan(resolved_settings),
    )

    if settings is not None:
        application.dependency_overrides[get_settings] = lambda: resolved_settings

    register_exception_handlers(application)

    prefix = resolved_settings.api_v1_prefix
    application.include_router(health_router, prefix=prefix)
    application.include_router(orders_router, prefix=prefix)
    application.include_router(returns_router, prefix=prefix)
    application.include_router(chat_router, prefix=prefix)

    return application


app: FastAPI = create_app()
