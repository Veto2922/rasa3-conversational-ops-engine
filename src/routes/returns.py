"""Returns router (`POST /returns`, `GET /returns/{return_code}`)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.exceptions import AppException
from src.database.repositories.order_repository import OrderRepository
from src.database.repositories.return_repository import ReturnRepository
from src.database.session import get_db
from src.schemas.return_request import (
    ReturnCreateRequest,
    ReturnResponse,
    normalize_return_code,
)
from src.services.return_service import ReturnService

router = APIRouter(prefix="/returns", tags=["Returns"])


def get_return_service(db: AsyncSession = Depends(get_db)) -> ReturnService:
    """Construct a ``ReturnService`` wired to the request-scoped session."""
    return ReturnService(
        db=db,
        order_repo=OrderRepository(db),
        return_repo=ReturnRepository(db),
    )


@router.post(
    "",
    response_model=ReturnResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_return(
    payload: ReturnCreateRequest,
    service: ReturnService = Depends(get_return_service),
) -> ReturnResponse:
    """Submit a return request for an eligible order."""
    return await service.create_return(payload)


@router.get("/{return_code}", response_model=ReturnResponse)
async def get_return(
    return_code: str,
    service: ReturnService = Depends(get_return_service),
) -> ReturnResponse:
    """Fetch a return request by public return code (`RET-XXXX`)."""
    try:
        normalized_code = normalize_return_code(return_code)
    except ValueError as exc:
        raise AppException(
            str(exc),
            error_code="VALIDATION_ERROR",
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        ) from exc
    return await service.get_return_by_code(normalized_code)
