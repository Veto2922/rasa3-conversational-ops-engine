"""Business logic service for shoe catalog queries and order placement."""

from __future__ import annotations

from typing import Optional, Tuple

from sqlalchemy.ext.asyncio import AsyncSession

from src.core.exceptions import (
    OrderNotFoundError,
    OutOfStockError,
    ShoeNotFoundError,
)
from src.core.logging import get_logger
from src.database.models.order import (
    RETURN_ELIGIBLE_STATUSES,
    Order,
    OrderStatus,
)
from src.database.models.shoe import Shoe
from src.database.repositories.order_repository import OrderRepository
from src.database.repositories.return_repository import ReturnRepository
from src.database.repositories.shoe_repository import ShoeRepository
from src.schemas.order import (
    OrderCreateRequest,
    OrderResponse,
    ShoeListResponse,
    ShoeResponse,
)

logger = get_logger(__name__)


def _evaluate_return_eligibility(
    order_status: str,
    has_active_return: bool,
) -> Tuple[bool, Optional[str]]:
    """Compute whether an order can accept a new return request."""
    if order_status not in RETURN_ELIGIBLE_STATUSES:
        return False, f"Order status is '{order_status}'."
    if has_active_return:
        return False, "Order already has an active or completed return request."
    return True, None


def _build_order_response(
    order: Order,
    *,
    shoe: Shoe,
    has_active_return: bool,
) -> OrderResponse:
    """Map an Order ORM instance and its Shoe SKU to an API OrderResponse."""
    eligible, reason = _evaluate_return_eligibility(order.status, has_active_return)
    return OrderResponse(
        order_code=order.order_code,
        customer_name=order.customer_name,
        shoe_id=order.shoe_id,
        shoe_model=shoe.name,
        size=float(shoe.size),
        status=order.status,
        total_price=float(order.total_price),
        eligible_for_return=eligible,
        ineligibility_reason=reason,
        created_at=order.created_at,
    )


class OrderService:
    """Handles catalog lookups, atomic order creation, and order retrieval."""

    def __init__(
        self,
        db: AsyncSession,
        shoe_repo: ShoeRepository,
        order_repo: OrderRepository,
        return_repo: ReturnRepository,
    ) -> None:
        """
        Initialize the service with injected session and repositories.

        Args:
            db: Active async database session controlling transactions.
            shoe_repo: Repository for ``shoes`` catalog access.
            order_repo: Repository for ``orders`` persistence.
            return_repo: Repository for return eligibility lookups.
        """
        self._db = db
        self._shoe_repo = shoe_repo
        self._order_repo = order_repo
        self._return_repo = return_repo

    async def list_shoes(
        self,
        *,
        name: Optional[str] = None,
        size: Optional[float] = None,
        in_stock: bool = False,
    ) -> ShoeListResponse:
        """Return filtered catalog SKUs wrapped with total count."""
        shoes = await self._shoe_repo.list_shoes(
            name=name,
            size=size,
            in_stock=in_stock,
        )
        items = [ShoeResponse.from_orm(shoe) for shoe in shoes]
        return ShoeListResponse(items=items, total=len(items))

    async def create_order(self, payload: OrderCreateRequest) -> OrderResponse:
        """
        Place a new shoe order and atomically decrement SKU inventory.

        Args:
            payload: Validated order creation request.

        Returns:
            Serialized ``OrderResponse`` for the created order.

        Raises:
            ShoeNotFoundError: If no SKU matches ``(shoe_model, size)``.
            OutOfStockError: If the matched SKU has zero available stock.
        """
        try:
            shoe = await self._shoe_repo.get_by_name_and_size(
                payload.shoe_model,
                payload.size,
                for_update=True,
            )
            if shoe is None:
                raise ShoeNotFoundError(
                    f"Shoe '{payload.shoe_model}' in size {payload.size} was not found.",
                    details={"shoe_model": payload.shoe_model, "size": payload.size},
                )

            decremented = await self._shoe_repo.decrement_stock(shoe.id, quantity=1)
            if not decremented:
                raise OutOfStockError(
                    f"Shoe '{shoe.name}' in size {float(shoe.size)} is out of stock.",
                    details={"shoe_id": shoe.id, "shoe_model": shoe.name},
                )

            order_code = await self._order_repo.get_next_order_code()
            order = await self._order_repo.create(
                Order(
                    order_code=order_code,
                    customer_name=payload.customer_name,
                    shoe_id=shoe.id,
                    status=OrderStatus.CONFIRMED.value,
                    total_price=shoe.price,
                )
            )
            await self._db.commit()
        except Exception:
            await self._db.rollback()
            raise

        logger.bind(
            order_code=order.order_code,
            shoe_id=shoe.id,
            customer_name=order.customer_name,
        ).info("Order created successfully")
        return _build_order_response(order, shoe=shoe, has_active_return=False)

    async def get_order_by_code(self, order_code: str) -> OrderResponse:
        """
        Fetch an order by public code with computed return eligibility.

        Args:
            order_code: Public order identifier (``ORD-XXXX``).

        Returns:
            Serialized ``OrderResponse`` including eligibility flags.

        Raises:
            OrderNotFoundError: If no order exists with ``order_code``.
        """
        normalized_code = order_code.strip().upper()
        order = await self._order_repo.get_by_code(normalized_code)
        if order is None:
            raise OrderNotFoundError(
                f"Order {normalized_code} was not found.",
                details={"order_code": normalized_code},
            )

        has_active = await self._return_repo.has_active_return(order.id)
        return _build_order_response(
            order,
            shoe=order.shoe,
            has_active_return=has_active,
        )
