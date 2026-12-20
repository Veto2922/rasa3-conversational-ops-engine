"""Async data access repository for the `orders` table."""

from __future__ import annotations

from typing import List, Optional

from sqlalchemy import func, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy.orm import joinedload

from src.database.models.order import Order

ORDER_CODE_SEQUENCE = "order_code_seq"
ORDER_CODE_START = 1001


class OrderRepository:
    """Encapsulates async SQLAlchemy queries and persistence for customer orders."""

    def __init__(self, db: AsyncSession) -> None:
        """
        Initialize the repository with an active async database session.

        Args:
            db: Scoped ``AsyncSession`` managed by the caller.
        """
        self._db = db

    async def get_by_id(self, order_id: int) -> Optional[Order]:
        """Fetch an order by its primary key."""
        return await self._db.get(Order, order_id)

    async def get_by_code(
        self,
        order_code: str,
        *,
        for_update: bool = False,
    ) -> Optional[Order]:
        """
        Fetch an order by public order code (normalized to uppercase).

        Args:
            order_code: Public order identifier (e.g. ``ORD-1001``).
            for_update: Acquire a row-level ``FOR UPDATE`` lock when True.
                Skips outer-join eager loading so PostgreSQL accepts the lock.

        Returns:
            Matching ``Order`` instance, or ``None`` if not found.
        """
        normalized_code = order_code.strip().upper()
        stmt = select(Order).where(Order.order_code == normalized_code)
        if for_update:
            stmt = stmt.with_for_update()
        else:
            stmt = stmt.options(joinedload(Order.shoe))
        result = await self._db.execute(stmt)
        return result.scalars().first()

    async def list_orders(self) -> List[Order]:
        """Return all orders ordered by ascending primary key."""
        stmt = select(Order).options(joinedload(Order.shoe)).order_by(Order.id.asc())
        result = await self._db.execute(stmt)
        return list(result.scalars().all())

    async def get_next_order_code(self) -> str:
        """
        Generate the next sequential public order code (``ORD-XXXX``).

        Uses the PostgreSQL ``order_code_seq`` sequence in production and
        falls back to ``MAX(id) + 1001`` on non-PostgreSQL backends (e.g.
        SQLite unit tests).
        """
        connection = await self._db.connection()
        if connection.dialect.name == "postgresql":
            result = await self._db.execute(
                text(f"SELECT nextval('{ORDER_CODE_SEQUENCE}')")
            )
            next_number = int(result.scalar_one())
        else:
            result = await self._db.execute(select(func.max(Order.id)))
            max_id = result.scalar() or 0
            next_number = int(max_id) + ORDER_CODE_START
        return f"ORD-{next_number:04d}"

    async def create(self, order: Order) -> Order:
        """Persist a new order inside the current transaction."""
        self._db.add(order)
        await self._db.flush()
        await self._db.refresh(order)
        return order
