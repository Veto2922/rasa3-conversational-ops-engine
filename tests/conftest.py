"""Shared pytest fixtures for service and FastAPI endpoint tests."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI

from src.core.config import Settings
from src.database.models import Order, ReturnRequest, Shoe
from src.main import create_app


@pytest.fixture
def test_settings() -> Settings:
    """Return isolated settings configured for automated testing."""
    return Settings(
        app_env="test",
        app_name="Shoes Test API",
        app_version="0.1.0-test",
        debug=False,
        rasa_url="http://rasa.test:5005",
        rasa_timeout_seconds=5.0,
    )


@pytest.fixture
def app(test_settings: Settings) -> FastAPI:
    """Return a fresh FastAPI application instance per test."""
    return create_app(settings=test_settings)


@pytest.fixture
def sample_timestamp() -> datetime:
    """Return a fixed UTC timestamp for deterministic assertions."""
    return datetime(2026, 12, 20, 19, 15, 0, tzinfo=timezone.utc)


@pytest.fixture
def sample_shoe() -> Shoe:
    """Return a sample in-stock Shoe ORM object."""
    return Shoe(
        id=1,
        name="Air Runner Pro",
        size=Decimal("42.0"),
        price=Decimal("120.00"),
        stock_quantity=5,
    )


@pytest.fixture
def sample_order(sample_shoe: Shoe, sample_timestamp: datetime) -> Order:
    """Return a sample delivered Order ORM object linked to sample_shoe."""
    order = Order(
        id=10,
        order_code="ORD-1001",
        customer_name="Bob Jones",
        shoe_id=sample_shoe.id,
        status="delivered",
        total_price=sample_shoe.price,
        created_at=sample_timestamp,
    )
    order.shoe = sample_shoe
    return order


@pytest.fixture
def sample_return(sample_order: Order, sample_timestamp: datetime) -> ReturnRequest:
    """Return a sample pending ReturnRequest ORM object."""
    return_request = ReturnRequest(
        id=20,
        return_code="RET-2001",
        order_id=sample_order.id,
        reason="The size is too small",
        status="pending",
        created_at=sample_timestamp,
    )
    return_request.order = sample_order
    return return_request


@pytest.fixture
def mock_db() -> MagicMock:
    """Return an AsyncSession-shaped mock with async transaction methods."""
    db = MagicMock()
    db.commit = AsyncMock()
    db.rollback = AsyncMock()
    db.execute = AsyncMock()
    db.flush = AsyncMock()
    db.refresh = AsyncMock()
    db.get = AsyncMock()
    return db
