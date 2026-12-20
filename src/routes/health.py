"""Health check router (`GET /api/v1/health`)."""

from __future__ import annotations

import httpx
from fastapi import APIRouter, Depends, status
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import Settings, get_settings
from src.core.logging import get_logger
from src.database.session import get_db
from src.routes.dependencies import get_http_client

logger = get_logger(__name__)

router = APIRouter(tags=["Health"])

_RASA_HEALTH_TIMEOUT_SECONDS = 2.0


async def _check_database(db: AsyncSession) -> bool:
    """Return True when the database responds to a lightweight probe."""
    try:
        await db.execute(text("SELECT 1"))
        return True
    except Exception as exc:  # noqa: BLE001 - health probe must report any DB failure as 503
        logger.warning("Database health check failed: {}", exc)
        return False


async def _check_rasa(
    http_client: httpx.AsyncClient,
    rasa_url: str,
) -> str:
    """Return Rasa connectivity status string without failing overall liveness."""
    try:
        response = await http_client.get(
            f"{rasa_url}/status",
            timeout=_RASA_HEALTH_TIMEOUT_SECONDS,
        )
        return "connected" if response.status_code < 500 else "unreachable"
    except httpx.HTTPError:
        return "unreachable"


@router.get("/health")
async def health_check(
    db: AsyncSession = Depends(get_db),
    http_client: httpx.AsyncClient = Depends(get_http_client),
    settings: Settings = Depends(get_settings),
) -> JSONResponse:
    """
    Report API liveness, PostgreSQL connectivity, and Rasa reachability.

    Returns HTTP 503 when PostgreSQL is unreachable.
    """
    db_ok = await _check_database(db)
    if not db_ok:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={
                "status": "degraded",
                "database": "disconnected",
                "rasa": "unknown",
                "version": settings.app_version,
            },
        )

    rasa_status = await _check_rasa(http_client, settings.rasa_url)
    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content={
            "status": "ok",
            "database": "connected",
            "rasa": rasa_status,
            "version": settings.app_version,
        },
    )
