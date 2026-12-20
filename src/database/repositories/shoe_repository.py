"""Async data access repository for the `shoes` table."""

from __future__ import annotations

from decimal import Decimal
from typing import List, Optional, Union

from sqlalchemy import func, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from src.database.models.shoe import Shoe

NumericLike = Union[Decimal, float, int, str]


class ShoeRepository:
    """Encapsulates async SQLAlchemy queries and inventory updates for shoes."""

    def __init__(self, db: AsyncSession) -> None:
        """
        Initialize the repository with an active async database session.

        Args:
            db: Scoped ``AsyncSession`` managed by the caller.
        """
        self._db = db

    async def list_shoes(
        self,
        *,
        name: Optional[str] = None,
        size: Optional[NumericLike] = None,
        in_stock: bool = False,
    ) -> List[Shoe]:
        """
        Return catalog shoes matching optional filter criteria.

        Args:
            name: Optional case-insensitive partial match on model name.
            size: Optional exact shoe size filter.
            in_stock: When True, include only SKUs with ``stock_quantity > 0``.

        Returns:
            Matching ``Shoe`` rows ordered by model name and size.
        """
        stmt = select(Shoe)
        if name is not None and name.strip():
            pattern = f"%{name.strip().lower()}%"
            stmt = stmt.where(func.lower(Shoe.name).like(pattern))
        if size is not None:
            stmt = stmt.where(Shoe.size == Decimal(str(size)))
        if in_stock:
            stmt = stmt.where(Shoe.stock_quantity > 0)

        stmt = stmt.order_by(Shoe.name.asc(), Shoe.size.asc())
        result = await self._db.execute(stmt)
        return list(result.scalars().all())

    async def get_by_id(self, shoe_id: int) -> Optional[Shoe]:
        """Fetch a shoe SKU by its primary key."""
        return await self._db.get(Shoe, shoe_id)

    async def get_by_name_and_size(
        self,
        name: str,
        size: NumericLike,
        *,
        for_update: bool = False,
    ) -> Optional[Shoe]:
        """
        Fetch a shoe SKU by case-insensitive exact model name and size.

        Args:
            name: Shoe model display name.
            size: Shoe size value (e.g. ``42`` or ``42.5``).
            for_update: Acquire a row-level ``FOR UPDATE`` lock when True.

        Returns:
            Matching ``Shoe`` instance, or ``None`` if not found.
        """
        normalized_name = name.strip().lower()
        stmt = select(Shoe).where(
            func.lower(Shoe.name) == normalized_name,
            Shoe.size == Decimal(str(size)),
        )
        if for_update:
            stmt = stmt.with_for_update()
        result = await self._db.execute(stmt)
        return result.scalars().first()

    async def decrement_stock(self, shoe_id: int, quantity: int = 1) -> bool:
        """
        Atomically decrement stock for a shoe SKU if enough units remain.

        Args:
            shoe_id: Primary key of the target ``shoes`` row.
            quantity: Number of units to reserve (must be positive).

        Returns:
            ``True`` if stock was decremented, ``False`` if unavailable.
        """
        if quantity <= 0:
            raise ValueError("Quantity to decrement must be positive.")

        stmt = (
            update(Shoe)
            .where(Shoe.id == shoe_id, Shoe.stock_quantity >= quantity)
            .values(stock_quantity=Shoe.stock_quantity - quantity)
        )
        result = await self._db.execute(stmt)
        return result.rowcount == 1

    async def create(self, shoe: Shoe) -> Shoe:
        """Persist a new shoe SKU inside the current transaction."""
        self._db.add(shoe)
        await self._db.flush()
        await self._db.refresh(shoe)
        return shoe
