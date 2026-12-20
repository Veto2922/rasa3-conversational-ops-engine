"""Create initial shoes, orders, and return_requests schema.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-20 21:35:00
"""

from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "0001_initial_schema"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create sequences, domain tables, constraints, and indexes."""
    op.execute(sa.text("CREATE SEQUENCE IF NOT EXISTS order_code_seq START WITH 1001"))
    op.execute(sa.text("CREATE SEQUENCE IF NOT EXISTS return_code_seq START WITH 2001"))

    op.create_table(
        "shoes",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("size", sa.Numeric(precision=4, scale=1), nullable=False),
        sa.Column("price", sa.Numeric(precision=10, scale=2), nullable=False),
        sa.Column(
            "stock_quantity",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.CheckConstraint("size > 0", name=op.f("ck_shoes_size_positive")),
        sa.CheckConstraint("price > 0", name=op.f("ck_shoes_price_positive")),
        sa.CheckConstraint(
            "stock_quantity >= 0",
            name=op.f("ck_shoes_stock_quantity_non_negative"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_shoes")),
        sa.UniqueConstraint("name", "size", name="uq_shoes_name_size"),
    )
    op.create_index(
        "ix_shoes_name_lower",
        "shoes",
        [sa.text("lower(name)")],
        unique=False,
    )

    op.create_table(
        "orders",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("order_code", sa.String(length=16), nullable=False),
        sa.Column("customer_name", sa.String(length=80), nullable=False),
        sa.Column("shoe_id", sa.Integer(), nullable=False),
        sa.Column(
            "status",
            sa.String(length=20),
            server_default=sa.text("'confirmed'"),
            nullable=False,
        ),
        sa.Column("total_price", sa.Numeric(precision=10, scale=2), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "order_code ~ '^ORD-[0-9]{4,}$'",
            name=op.f("ck_orders_order_code_format"),
        ),
        sa.CheckConstraint(
            "char_length(trim(customer_name)) >= 2",
            name=op.f("ck_orders_customer_name_min_length"),
        ),
        sa.CheckConstraint(
            "status IN ('confirmed', 'delivered', 'returned', 'cancelled')",
            name=op.f("ck_orders_status_valid"),
        ),
        sa.CheckConstraint(
            "total_price > 0",
            name=op.f("ck_orders_total_price_positive"),
        ),
        sa.ForeignKeyConstraint(
            ["shoe_id"],
            ["shoes.id"],
            name=op.f("fk_orders_shoe_id_shoes"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_orders")),
    )
    op.create_index("ix_orders_shoe_id", "orders", ["shoe_id"], unique=False)
    op.create_index(
        "uq_orders_order_code",
        "orders",
        ["order_code"],
        unique=True,
    )

    op.create_table(
        "return_requests",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("return_code", sa.String(length=16), nullable=False),
        sa.Column("order_id", sa.Integer(), nullable=False),
        sa.Column("reason", sa.String(length=300), nullable=False),
        sa.Column(
            "status",
            sa.String(length=20),
            server_default=sa.text("'pending'"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "return_code ~ '^RET-[0-9]{4,}$'",
            name=op.f("ck_return_requests_return_code_format"),
        ),
        sa.CheckConstraint(
            "char_length(trim(reason)) >= 3",
            name=op.f("ck_return_requests_reason_min_length"),
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'approved', 'rejected', 'completed')",
            name=op.f("ck_return_requests_status_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["order_id"],
            ["orders.id"],
            name=op.f("fk_return_requests_order_id_orders"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_return_requests")),
    )
    op.create_index(
        "ix_return_requests_order_id",
        "return_requests",
        ["order_id"],
        unique=False,
    )
    op.create_index(
        "uq_return_requests_return_code",
        "return_requests",
        ["return_code"],
        unique=True,
    )
    op.create_index(
        "uq_return_requests_active_order",
        "return_requests",
        ["order_id"],
        unique=True,
        postgresql_where=sa.text("status IN ('pending', 'approved', 'completed')"),
    )


def downgrade() -> None:
    """Drop indexes, domain tables, and sequences in reverse dependency order."""
    op.drop_index(
        "uq_return_requests_active_order",
        table_name="return_requests",
        postgresql_where=sa.text("status IN ('pending', 'approved', 'completed')"),
    )
    op.drop_index("uq_return_requests_return_code", table_name="return_requests")
    op.drop_index("ix_return_requests_order_id", table_name="return_requests")
    op.drop_table("return_requests")

    op.drop_index("uq_orders_order_code", table_name="orders")
    op.drop_index("ix_orders_shoe_id", table_name="orders")
    op.drop_table("orders")

    op.drop_index("ix_shoes_name_lower", table_name="shoes")
    op.drop_table("shoes")

    op.execute(sa.text("DROP SEQUENCE IF EXISTS return_code_seq"))
    op.execute(sa.text("DROP SEQUENCE IF EXISTS order_code_seq"))
