"""Business logic service for submitting and retrieving return requests."""

from __future__ import annotations

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.exceptions import (
    DuplicateReturnRequestError,
    OrderNotEligibleForReturnError,
    OrderNotFoundError,
    ReturnNotFoundError,
)
from src.core.logging import get_logger
from src.database.models.order import RETURN_ELIGIBLE_STATUSES
from src.database.models.return_request import ReturnRequest, ReturnStatus
from src.database.repositories.order_repository import OrderRepository
from src.database.repositories.return_repository import ReturnRepository
from src.schemas.return_request import ReturnCreateRequest, ReturnResponse

logger = get_logger(__name__)


def _build_return_response(
    return_request: ReturnRequest,
    *,
    order_code: str,
) -> ReturnResponse:
    """Map a ReturnRequest ORM instance to an API ReturnResponse."""
    return ReturnResponse(
        return_code=return_request.return_code,
        order_code=order_code,
        reason=return_request.reason,
        status=return_request.status,
        created_at=return_request.created_at,
    )


class ReturnService:
    """Handles return eligibility validation, creation, and lookup."""

    def __init__(
        self,
        db: AsyncSession,
        order_repo: OrderRepository,
        return_repo: ReturnRepository,
    ) -> None:
        """
        Initialize the service with injected session and repositories.

        Args:
            db: Active async database session controlling transactions.
            order_repo: Repository for locking and validating target orders.
            return_repo: Repository for ``return_requests`` persistence.
        """
        self._db = db
        self._order_repo = order_repo
        self._return_repo = return_repo

    async def create_return(self, payload: ReturnCreateRequest) -> ReturnResponse:
        """
        Submit a return request for an eligible order.

        Args:
            payload: Validated return creation request.

        Returns:
            Serialized ``ReturnResponse`` for the created return request.

        Raises:
            OrderNotFoundError: If the target order does not exist.
            OrderNotEligibleForReturnError: If order status forbids returns.
            DuplicateReturnRequestError: If an active/completed return exists.
        """
        try:
            order = await self._order_repo.get_by_code(
                payload.order_code,
                for_update=True,
            )
            if order is None:
                raise OrderNotFoundError(
                    f"Order {payload.order_code} was not found.",
                    details={"order_code": payload.order_code},
                )

            if order.status not in RETURN_ELIGIBLE_STATUSES:
                raise OrderNotEligibleForReturnError(
                    f"Order {order.order_code} is not eligible for return "
                    f"(status='{order.status}').",
                    details={"order_code": order.order_code, "status": order.status},
                )

            if await self._return_repo.has_active_return(order.id):
                raise DuplicateReturnRequestError(
                    f"Order {order.order_code} already has an active or completed "
                    "return request.",
                    details={"order_code": order.order_code},
                )

            return_code = await self._return_repo.get_next_return_code()
            return_request = await self._return_repo.create(
                ReturnRequest(
                    return_code=return_code,
                    order_id=order.id,
                    reason=payload.reason,
                    status=ReturnStatus.PENDING.value,
                )
            )
            await self._db.commit()
        except IntegrityError as exc:
            await self._db.rollback()
            raise DuplicateReturnRequestError(
                f"Order {payload.order_code} already has an active or completed "
                "return request.",
                details={"order_code": payload.order_code},
            ) from exc
        except Exception:
            await self._db.rollback()
            raise

        logger.bind(
            return_code=return_request.return_code,
            order_code=order.order_code,
        ).info("Return request created successfully")
        return _build_return_response(return_request, order_code=order.order_code)

    async def get_return_by_code(self, return_code: str) -> ReturnResponse:
        """
        Fetch a return request by its public code.

        Args:
            return_code: Public return identifier (``RET-XXXX``).

        Returns:
            Serialized ``ReturnResponse``.

        Raises:
            ReturnNotFoundError: If no return exists with ``return_code``.
        """
        normalized_code = return_code.strip().upper()
        return_request = await self._return_repo.get_by_code(normalized_code)
        if return_request is None:
            raise ReturnNotFoundError(
                f"Return request {normalized_code} was not found.",
                details={"return_code": normalized_code},
            )

        return _build_return_response(
            return_request,
            order_code=return_request.order.order_code,
        )
