"""Idempotent async database seed script for sample shoes and demo orders.

Run with:
    python -m src.database.seed
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from decimal import Decimal
from typing import Dict, Tuple

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import get_settings
from src.core.logging import configure_logging, get_logger
from src.database.models.order import Order, OrderStatus
from src.database.models.shoe import Shoe
from src.database.repositories.order_repository import (
    ORDER_CODE_SEQUENCE,
    ORDER_CODE_START,
    OrderRepository,
)
from src.database.repositories.shoe_repository import ShoeRepository
from src.database.session import get_engine, get_session_factory

logger = get_logger(__name__)

ShoeKey = Tuple[str, Decimal]


@dataclass(frozen=True)
class ShoeSeed:
    """Immutable definition for a seeded shoe SKU."""

    name: str
    size: Decimal
    price: Decimal
    stock_quantity: int


@dataclass(frozen=True)
class OrderSeed:
    """Immutable definition for a seeded demo order."""

    order_code: str
    customer_name: str
    shoe_name: str
    shoe_size: Decimal
    status: OrderStatus


# 4 models across sizes 40-43, matching docs/database_schema.md and
# docs/api_contracts.md (includes stock_quantity=0 for out-of-stock testing).
SAMPLE_SHOES: Tuple[ShoeSeed, ...] = (
    ShoeSeed("Air Runner Pro", Decimal("40.0"), Decimal("120.00"), 6),
    ShoeSeed("Air Runner Pro", Decimal("41.0"), Decimal("120.00"), 4),
    ShoeSeed("Air Runner Pro", Decimal("42.0"), Decimal("120.00"), 5),
    ShoeSeed("Air Runner Pro", Decimal("43.0"), Decimal("120.00"), 0),
    ShoeSeed("Classic Street", Decimal("40.0"), Decimal("95.00"), 8),
    ShoeSeed("Classic Street", Decimal("41.0"), Decimal("95.00"), 7),
    ShoeSeed("Classic Street", Decimal("42.0"), Decimal("95.00"), 5),
    ShoeSeed("Classic Street", Decimal("43.0"), Decimal("95.00"), 3),
    ShoeSeed("Trail Blazer X", Decimal("40.0"), Decimal("135.00"), 4),
    ShoeSeed("Trail Blazer X", Decimal("41.0"), Decimal("135.00"), 5),
    ShoeSeed("Trail Blazer X", Decimal("42.0"), Decimal("135.00"), 3),
    ShoeSeed("Trail Blazer X", Decimal("43.0"), Decimal("135.00"), 2),
    ShoeSeed("Urban Glide", Decimal("40.0"), Decimal("110.00"), 6),
    ShoeSeed("Urban Glide", Decimal("41.0"), Decimal("110.00"), 4),
    ShoeSeed("Urban Glide", Decimal("42.0"), Decimal("110.00"), 6),
    ShoeSeed("Urban Glide", Decimal("43.0"), Decimal("110.00"), 0),
)

# Pre-existing orders for testing return workflows immediately.
# No return_requests are seeded so ORD-1001 can immediately create RET-2001.
SAMPLE_ORDERS: Tuple[OrderSeed, ...] = (
    OrderSeed(
        order_code="ORD-1001",
        customer_name="Bob Jones",
        shoe_name="Air Runner Pro",
        shoe_size=Decimal("42.0"),
        status=OrderStatus.DELIVERED,
    ),
    OrderSeed(
        order_code="ORD-1002",
        customer_name="David Park",
        shoe_name="Trail Blazer X",
        shoe_size=Decimal("41.0"),
        status=OrderStatus.CONFIRMED,
    ),
    OrderSeed(
        order_code="ORD-1003",
        customer_name="Cara Lee",
        shoe_name="Classic Street",
        shoe_size=Decimal("40.0"),
        status=OrderStatus.RETURNED,
    ),
)


def _shoe_key(name: str, size: Decimal) -> ShoeKey:
    """Return a normalized dictionary key for matching shoe SKUs."""
    return (name.strip().lower(), size)


async def seed_shoes(shoe_repo: ShoeRepository) -> Tuple[Dict[ShoeKey, Shoe], int]:
    """
    Insert missing sample shoe SKUs without modifying existing rows.

    Returns:
        Tuple of ``(shoes_by_key, created_count)``.
    """
    shoes_by_key: Dict[ShoeKey, Shoe] = {}
    created_count = 0

    for item in SAMPLE_SHOES:
        existing = await shoe_repo.get_by_name_and_size(item.name, item.size)
        if existing is not None:
            shoes_by_key[_shoe_key(item.name, item.size)] = existing
            continue

        created = await shoe_repo.create(
            Shoe(
                name=item.name,
                size=item.size,
                price=item.price,
                stock_quantity=item.stock_quantity,
            )
        )
        shoes_by_key[_shoe_key(item.name, item.size)] = created
        created_count += 1

    return shoes_by_key, created_count


async def seed_orders(
    order_repo: OrderRepository,
    shoes_by_key: Dict[ShoeKey, Shoe],
) -> int:
    """
    Insert missing demo orders using seeded shoe prices as total_price.

    Returns:
        Number of newly created order rows.
    """
    created_count = 0

    for item in SAMPLE_ORDERS:
        existing = await order_repo.get_by_code(item.order_code)
        if existing is not None:
            continue

        shoe = shoes_by_key.get(_shoe_key(item.shoe_name, item.shoe_size))
        if shoe is None:
            raise ValueError(
                f"Seed order {item.order_code} references missing shoe "
                f"{item.shoe_name!r} (size {item.shoe_size})."
            )

        await order_repo.create(
            Order(
                order_code=item.order_code,
                customer_name=item.customer_name,
                shoe_id=shoe.id,
                status=item.status.value,
                total_price=shoe.price,
            )
        )
        created_count += 1

    return created_count


async def sync_order_code_sequence(db: AsyncSession) -> None:
    """
    Advance PostgreSQL ``order_code_seq`` past the highest existing order code.

    Prevents sequence collisions after inserting explicit ``ORD-1001..1003``
    rows while never rewinding past higher production order codes.
    """
    connection = await db.connection()
    if connection.dialect.name != "postgresql":
        return

    min_seeded_number = max(
        int(order.order_code.split("-")[1]) for order in SAMPLE_ORDERS
    )
    baseline = ORDER_CODE_START - 1
    await db.execute(
        text(
            f"SELECT setval("
            f"'{ORDER_CODE_SEQUENCE}', "
            f"GREATEST("
            f"COALESCE((SELECT MAX(CAST(substring(order_code FROM 5) AS INTEGER)) "
            f"FROM orders), :baseline), "
            f":min_seeded"
            f"), "
            f"true"
            f")"
        ),
        {"baseline": baseline, "min_seeded": min_seeded_number},
    )


async def seed_database(db: AsyncSession) -> Dict[str, int]:
    """
    Run the full idempotent seed workflow inside a single transaction.

    Args:
        db: Active ``AsyncSession`` used for seeding.

    Returns:
        Summary dictionary with ``shoes_created`` and ``orders_created`` counts.
    """
    shoe_repo = ShoeRepository(db)
    order_repo = OrderRepository(db)

    try:
        shoes_by_key, shoes_created = await seed_shoes(shoe_repo)
        orders_created = await seed_orders(order_repo, shoes_by_key)
        await sync_order_code_sequence(db)
        await db.commit()
    except Exception:
        await db.rollback()
        logger.exception("Database seeding failed; transaction rolled back")
        raise

    summary = {
        "shoes_created": shoes_created,
        "orders_created": orders_created,
    }
    logger.info(
        "Database seeding complete (shoes_created={}, orders_created={})",
        shoes_created,
        orders_created,
    )
    return summary


async def run_seed() -> None:
    """Configure logging, seed the database, and dispose the async engine."""
    settings = get_settings()
    configure_logging(
        level=settings.log_level,
        log_format=settings.log_format,
        service_name="seed",
        log_dir=settings.log_dir,
        rotation=settings.log_rotation,
        retention=settings.log_retention,
    )

    session_factory = get_session_factory()
    engine = get_engine()
    try:
        async with session_factory() as db:
            await seed_database(db)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(run_seed())
