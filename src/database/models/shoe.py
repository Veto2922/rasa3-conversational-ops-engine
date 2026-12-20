"""SQLAlchemy ORM model for the `shoes` catalog table."""

from __future__ import annotations

from typing import TYPE_CHECKING, List

from sqlalchemy import (
    CheckConstraint,
    Column,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import relationship

from src.database.base import Base

if TYPE_CHECKING:
    from src.database.models.order import Order


class Shoe(Base):
    """Represents a single `(name, size)` shoe SKU variant in inventory."""

    __tablename__ = "shoes"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(120), nullable=False)
    size = Column(Numeric(4, 1), nullable=False)
    price = Column(Numeric(10, 2), nullable=False)
    stock_quantity = Column(
        Integer,
        nullable=False,
        default=0,
        server_default=text("0"),
    )

    orders: List[Order] = relationship(
        "Order",
        back_populates="shoe",
        passive_deletes=True,
    )

    __table_args__ = (
        UniqueConstraint("name", "size", name="uq_shoes_name_size"),
        CheckConstraint("size > 0", name="size_positive"),
        CheckConstraint("price > 0", name="price_positive"),
        CheckConstraint("stock_quantity >= 0", name="stock_quantity_non_negative"),
        Index("ix_shoes_name_lower", func.lower(name)),
    )

    def __repr__(self) -> str:
        """Return a readable debug representation of the shoe SKU."""
        return (
            f"Shoe(id={self.id!r}, name={self.name!r}, size={self.size!r}, "
            f"price={self.price!r}, stock_quantity={self.stock_quantity!r})"
        )
