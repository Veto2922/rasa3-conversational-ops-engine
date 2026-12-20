"""Orders router (`GET /shoes`, `POST /orders`, `GET /orders/{order_code}`)."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.exceptions import AppException
from src.database.repositories.order_repository import OrderRepository
from src.database.repositories.return_repository import ReturnRepository
from src.database.repositories.shoe_repository import ShoeRepository
from src.database.session import get_db
from src.schemas.order import (
    OrderCreateRequest,
    OrderResponse,
    ShoeListResponse,
    normalize_order_code,
)
from src.services.order_service import OrderService

router = APIRouter(prefix="/orders", tags=["Orders"])


def get_order_service(db: AsyncSession = Depends(get_db)) -> OrderService:
    """Construct an ``OrderService`` wired to the request-scoped session."""
    return OrderService(
        db=db,
        shoe_repo=ShoeRepository(db),
        order_repo=OrderRepository(db),
        return_repo=ReturnRepository(db),
    )


@router.get("/shoes", response_model=ShoeListResponse)
async def list_shoes(
    name: Optional[str] = Query(
        default=None,
        description="Case-insensitive partial match on shoe model name.",
    ),
    size: Optional[float] = Query(
        default=None,
        gt=0.0,
        le=50.0,
        description="Exact shoe size filter (e.g. 42 or 42.5).",
    ),
    in_stock: bool = Query(
        default=False,
        description="When true, return only SKUs with stock_quantity > 0.",
    ),
    service: OrderService = Depends(get_order_service),
) -> ShoeListResponse:
    """List shoe catalog SKUs with optional filtering."""
    return await service.list_shoes(name=name, size=size, in_stock=in_stock)


@router.post(
    "",
    response_model=OrderResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_order(
    payload: OrderCreateRequest,
    service: OrderService = Depends(get_order_service),
) -> OrderResponse:
    """Place a new shoe order and atomically decrement inventory."""
    return await service.create_order(payload)


@router.get("/{order_code}", response_model=OrderResponse)
async def get_order(
    order_code: str,
    service: OrderService = Depends(get_order_service),
) -> OrderResponse:
    """Fetch an order by public order code (`ORD-XXXX`)."""
    try:
        normalized_code = normalize_order_code(order_code)
    except ValueError as exc:
        raise AppException(
            str(exc),
            error_code="VALIDATION_ERROR",
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        ) from exc
    return await service.get_order_by_code(normalized_code)
