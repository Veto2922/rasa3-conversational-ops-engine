"""FastAPI endpoint tests covering routes, DI overrides, and error envelopes."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.core.exceptions import (
    ChatServiceUnavailableError,
    DuplicateReturnRequestError,
    OrderNotFoundError,
    OutOfStockError,
    ReturnNotFoundError,
    ShoeNotFoundError,
)
from src.database.models import Order, ReturnRequest, Shoe
from src.database.session import get_db
from src.routes.chat import get_chat_service
from src.routes.dependencies import get_http_client
from src.routes.orders import get_order_service
from src.routes.returns import get_return_service
from src.schemas import (
    ChatMessage,
    ChatResponse,
    OrderResponse,
    ReturnResponse,
    ShoeListResponse,
    ShoeResponse,
)


def test_health_endpoint_ok(app: FastAPI, mock_db: MagicMock) -> None:
    """GET /api/v1/health returns 200 when DB responds."""
    rasa_response = MagicMock(status_code=200)
    http_client = MagicMock()
    http_client.get = AsyncMock(return_value=rasa_response)

    async def override_db():
        yield mock_db

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_http_client] = lambda: http_client

    with TestClient(app) as client:
        res = client.get("/api/v1/health")

    assert res.status_code == 200
    assert res.json() == {
        "status": "ok",
        "database": "connected",
        "rasa": "connected",
        "version": "0.1.0-test",
    }


def test_health_endpoint_degraded_when_db_down(
    app: FastAPI,
    mock_db: MagicMock,
) -> None:
    """GET /api/v1/health returns 503 when DB probe fails."""
    mock_db.execute = AsyncMock(side_effect=RuntimeError("db down"))

    async def override_db():
        yield mock_db

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_http_client] = lambda: MagicMock()

    with TestClient(app) as client:
        res = client.get("/api/v1/health")

    assert res.status_code == 503
    assert res.json()["status"] == "degraded"
    assert res.json()["database"] == "disconnected"


def test_health_endpoint_rasa_unreachable(app: FastAPI, mock_db: MagicMock) -> None:
    """GET /api/v1/health remains 200 when DB is up but Rasa is unreachable."""
    http_client = MagicMock()
    http_client.get = AsyncMock(side_effect=httpx.ConnectError("offline"))

    async def override_db():
        yield mock_db

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_http_client] = lambda: http_client

    with TestClient(app) as client:
        res = client.get("/api/v1/health")

    assert res.status_code == 200
    assert res.json()["rasa"] == "unreachable"


def test_list_shoes_and_create_order_routes(
    app: FastAPI,
    sample_shoe: Shoe,
    sample_order: Order,
) -> None:
    """Orders routes return catalog listings, 201 on create, and error envelopes."""
    mock_service = MagicMock()
    mock_service.list_shoes = AsyncMock(
        return_value=ShoeListResponse(
            items=[ShoeResponse.from_orm(sample_shoe)],
            total=1,
        )
    )
    order_payload = OrderResponse(
        order_code=sample_order.order_code,
        customer_name=sample_order.customer_name,
        shoe_id=sample_shoe.id,
        shoe_model=sample_shoe.name,
        size=42.0,
        status="confirmed",
        total_price=120.0,
        eligible_for_return=True,
        created_at=sample_order.created_at,
    )
    mock_service.create_order = AsyncMock(return_value=order_payload)
    app.dependency_overrides[get_order_service] = lambda: mock_service

    with TestClient(app) as client:
        shoes_res = client.get("/api/v1/orders/shoes?name=Air&in_stock=true")
        create_res = client.post(
            "/api/v1/orders",
            json={
                "shoe_model": "Air Runner Pro",
                "size": 42.0,
                "customer_name": "Bob Jones",
            },
        )
        invalid_res = client.post(
            "/api/v1/orders",
            json={"shoe_model": " ", "size": -1, "customer_name": "A"},
        )

    assert shoes_res.status_code == 200
    assert shoes_res.json()["total"] == 1
    assert create_res.status_code == 201
    assert create_res.json()["order_code"] == "ORD-1001"
    assert invalid_res.status_code == 422
    assert invalid_res.json()["error"]["code"] == "VALIDATION_ERROR"


def test_order_error_envelopes(app: FastAPI) -> None:
    """Order routes map domain exceptions and invalid path codes cleanly."""
    mock_service = MagicMock()
    mock_service.create_order = AsyncMock(
        side_effect=OutOfStockError("Out of stock.")
    )
    mock_service.get_order_by_code = AsyncMock(
        side_effect=OrderNotFoundError("Order ORD-9999 was not found.")
    )
    app.dependency_overrides[get_order_service] = lambda: mock_service

    with TestClient(app) as client:
        conflict_res = client.post(
            "/api/v1/orders",
            json={"shoe_model": "Air Runner Pro", "size": 43, "customer_name": "Bob"},
        )
        not_found_res = client.get("/api/v1/orders/ord-9999")
        bad_code_res = client.get("/api/v1/orders/BAD-1")

    assert conflict_res.status_code == 409
    assert conflict_res.json()["error"]["code"] == "OUT_OF_STOCK"
    assert not_found_res.status_code == 404
    assert not_found_res.json()["error"]["code"] == "ORDER_NOT_FOUND"
    assert bad_code_res.status_code == 422
    assert bad_code_res.json()["error"]["code"] == "VALIDATION_ERROR"

    mock_service.create_order = AsyncMock(
        side_effect=ShoeNotFoundError("Not found.")
    )
    with TestClient(app) as client:
        shoe_404 = client.post(
            "/api/v1/orders",
            json={"shoe_model": "Ghost", "size": 42, "customer_name": "Bob"},
        )
    assert shoe_404.status_code == 404
    assert shoe_404.json()["error"]["code"] == "SHOE_NOT_FOUND"


def test_return_routes_happy_and_errors(
    app: FastAPI,
    sample_return: ReturnRequest,
) -> None:
    """Returns routes support create/lookup and map conflict/404/422 errors."""
    mock_service = MagicMock()
    return_payload = ReturnResponse(
        return_code=sample_return.return_code,
        order_code="ORD-1001",
        reason=sample_return.reason,
        status=sample_return.status,
        created_at=sample_return.created_at,
    )
    mock_service.create_return = AsyncMock(return_value=return_payload)
    mock_service.get_return_by_code = AsyncMock(return_value=return_payload)
    app.dependency_overrides[get_return_service] = lambda: mock_service

    with TestClient(app) as client:
        create_res = client.post(
            "/api/v1/returns",
            json={"order_code": "ord-1001", "reason": "The size is too small"},
        )
        get_res = client.get("/api/v1/returns/ret-2001")
        bad_code_res = client.get("/api/v1/returns/INVALID")

    assert create_res.status_code == 201
    assert create_res.json()["return_code"] == "RET-2001"
    assert get_res.status_code == 200
    assert get_res.json()["order_code"] == "ORD-1001"
    assert bad_code_res.status_code == 422
    assert bad_code_res.json()["error"]["code"] == "VALIDATION_ERROR"

    mock_service.create_return = AsyncMock(
        side_effect=DuplicateReturnRequestError("Already exists.")
    )
    mock_service.get_return_by_code = AsyncMock(
        side_effect=ReturnNotFoundError("Not found.")
    )
    with TestClient(app) as client:
        dup_res = client.post(
            "/api/v1/returns",
            json={"order_code": "ORD-1001", "reason": "Duplicate"},
        )
        missing_res = client.get("/api/v1/returns/RET-9999")

    assert dup_res.status_code == 409
    assert dup_res.json()["error"]["code"] == "DUPLICATE_RETURN"
    assert missing_res.status_code == 404
    assert missing_res.json()["error"]["code"] == "RETURN_NOT_FOUND"


def test_chat_route_success_and_unavailable(app: FastAPI) -> None:
    """POST /api/v1/chat returns normalized replies and 503 when Rasa is down."""
    mock_service = MagicMock()
    mock_service.send_message = AsyncMock(
        return_value=ChatResponse(
            sender_id="user-1",
            messages=[ChatMessage(text="How can I help?", buttons=[])],
        )
    )
    app.dependency_overrides[get_chat_service] = lambda: mock_service

    with TestClient(app) as client:
        ok_res = client.post(
            "/api/v1/chat",
            json={"sender_id": "user-1", "message": "Hello"},
        )
        bad_res = client.post(
            "/api/v1/chat",
            json={"sender_id": "   ", "message": ""},
        )

    assert ok_res.status_code == 200
    assert ok_res.json()["messages"][0]["text"] == "How can I help?"
    assert bad_res.status_code == 422
    assert bad_res.json()["error"]["code"] == "VALIDATION_ERROR"

    mock_service.send_message = AsyncMock(
        side_effect=ChatServiceUnavailableError("Rasa down.")
    )
    with TestClient(app) as client:
        down_res = client.post(
            "/api/v1/chat",
            json={"sender_id": "user-1", "message": "Hello"},
        )
    assert down_res.status_code == 503
    assert down_res.json()["error"]["code"] == "RASA_UNAVAILABLE"
