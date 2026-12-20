"""FastAPI router exports."""

from src.routes.chat import router as chat_router
from src.routes.health import router as health_router
from src.routes.orders import router as orders_router
from src.routes.returns import router as returns_router

__all__ = [
    "chat_router",
    "health_router",
    "orders_router",
    "returns_router",
]
