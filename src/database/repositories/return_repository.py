"""Async data access repository for the `return_requests` table."""

from __future__ import annotations

from typing import Optional

from sqlalchemy import func, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy.orm import joinedload

from src.database.models.return_request import (
    ACTIVE_RETURN_STATUSES,
    ReturnRequest,
)

RETURN_CODE_SEQUENCE = "return_code_seq"
RETURN_CODE_START = 2001


class ReturnRepository:
    """Encapsulates async SQLAlchemy queries and persistence for return requests."""

    def __init__(self, db: AsyncSession) -> None:
        """
        Initialize the repository with an active async database session.

        Args:
            db: Scoped ``AsyncSession`` managed by the caller.
        """
        self._db = db

    async def get_by_id(self, return_id: int) -> Optional[ReturnRequest]:
        """Fetch a return request by its primary key."""
        return await self._db.get(ReturnRequest, return_id)

    async def get_by_code(self, return_code: str) -> Optional[ReturnRequest]:
        """
        Fetch a return request by public return code (normalized to uppercase).

        Args:
            return_code: Public return identifier (e.g. ``RET-2001``).

        Returns:
            Matching ``ReturnRequest`` with its parent ``order`` loaded, or ``None``.
        """
        normalized_code = return_code.strip().upper()
        stmt = (
            select(ReturnRequest)
            .options(joinedload(ReturnRequest.order))
            .where(ReturnRequest.return_code == normalized_code)
        )
        result = await self._db.execute(stmt)
        return result.scalars().first()

    async def get_active_for_order(self, order_id: int) -> Optional[ReturnRequest]:
        """
        Return the active or completed return request for an order, if any.

        Active statuses are defined by ``ACTIVE_RETURN_STATUSES``
        (``pending``, ``approved``, ``completed``).
        """
        stmt = select(ReturnRequest).where(
            ReturnRequest.order_id == order_id,
            ReturnRequest.status.in_(ACTIVE_RETURN_STATUSES),
        )
        result = await self._db.execute(stmt)
        return result.scalars().first()

    async def has_active_return(self, order_id: int) -> bool:
        """Return True if the order has a pending, approved, or completed return."""
        return (await self.get_active_for_order(order_id)) is not None

    async def get_next_return_code(self) -> str:
        """
        Generate the next sequential public return code (``RET-XXXX``).

        Uses the PostgreSQL ``return_code_seq`` sequence in production and
        falls back to ``MAX(id) + 2001`` on non-PostgreSQL backends (e.g.
        SQLite unit tests).
        """
        connection = await self._db.connection()
        if connection.dialect.name == "postgresql":
            result = await self._db.execute(
                text(f"SELECT nextval('{RETURN_CODE_SEQUENCE}')")
            )
            next_number = int(result.scalar_one())
        else:
            result = await self._db.execute(select(func.max(ReturnRequest.id)))
            max_id = result.scalar() or 0
            next_number = int(max_id) + RETURN_CODE_START
        return f"RET-{next_number:04d}"

    async def create(self, return_request: ReturnRequest) -> ReturnRequest:
        """Persist a new return request inside the current transaction."""
        self._db.add(return_request)
        await self._db.flush()
        await self._db.refresh(return_request)
        return return_request
