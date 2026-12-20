"""Custom domain exceptions and FastAPI error handlers."""

from typing import Any, Dict, Optional

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from src.core.logging import get_logger

logger = get_logger(__name__)


class AppException(Exception):
    """Base application exception carrying an HTTP status and stable error code."""

    status_code: int = status.HTTP_500_INTERNAL_SERVER_ERROR
    error_code: str = "INTERNAL_ERROR"

    def __init__(
        self,
        message: str,
        *,
        error_code: Optional[str] = None,
        status_code: Optional[int] = None,
        details: Optional[Dict[str, Any]] = None,
    ) -> None:
        """
        Initialize an application exception.

        Args:
            message: Human-readable, actionable error description.
            error_code: Optional override for the machine-readable error code.
            status_code: Optional override for the HTTP status code.
            details: Optional structured context for debugging or clients.
        """
        super().__init__(message)
        self.message = message
        if error_code is not None:
            self.error_code = error_code
        if status_code is not None:
            self.status_code = status_code
        self.details = details


class ShoeNotFoundError(AppException):
    """Raised when a requested shoe model/size SKU does not exist."""

    status_code = status.HTTP_404_NOT_FOUND
    error_code = "SHOE_NOT_FOUND"


class OrderNotFoundError(AppException):
    """Raised when an order cannot be found by its order code."""

    status_code = status.HTTP_404_NOT_FOUND
    error_code = "ORDER_NOT_FOUND"


class ReturnNotFoundError(AppException):
    """Raised when a return request cannot be found by its return code."""

    status_code = status.HTTP_404_NOT_FOUND
    error_code = "RETURN_NOT_FOUND"


class OutOfStockError(AppException):
    """Raised when a requested shoe SKU has zero available stock."""

    status_code = status.HTTP_409_CONFLICT
    error_code = "OUT_OF_STOCK"


class OrderNotEligibleForReturnError(AppException):
    """Raised when an order's status does not permit a return request."""

    status_code = status.HTTP_409_CONFLICT
    error_code = "ORDER_NOT_ELIGIBLE"


class DuplicateReturnRequestError(AppException):
    """Raised when an order already has an active or completed return request."""

    status_code = status.HTTP_409_CONFLICT
    error_code = "DUPLICATE_RETURN"


class ChatServiceUnavailableError(AppException):
    """Raised when the upstream Rasa server is unreachable or times out."""

    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    error_code = "RASA_UNAVAILABLE"


def _error_response(
    status_code: int,
    code: str,
    message: str,
    details: Optional[Any] = None,
) -> JSONResponse:
    """Build a JSONResponse matching the standard API error envelope."""
    return JSONResponse(
        status_code=status_code,
        content={
            "error": {
                "code": code,
                "message": message,
                "details": details,
            }
        },
    )


async def app_exception_handler(request: Request, exc: AppException) -> JSONResponse:
    """Handle domain AppException instances with structured logging."""
    logger.bind(
        error_code=exc.error_code,
        status_code=exc.status_code,
        path=request.url.path,
        method=request.method,
    ).warning("Handled application error: {}", exc.message)
    return _error_response(
        status_code=exc.status_code,
        code=exc.error_code,
        message=exc.message,
        details=exc.details,
    )


async def validation_exception_handler(
    request: Request,
    exc: RequestValidationError,
) -> JSONResponse:
    """Normalize FastAPI/Pydantic validation errors to the standard envelope."""
    logger.bind(path=request.url.path, method=request.method).info(
        "Request validation failed"
    )
    return _error_response(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        code="VALIDATION_ERROR",
        message="Invalid request payload or parameters.",
        details={"errors": exc.errors()},
    )


async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """Log unexpected errors without leaking internal details to clients."""
    logger.bind(path=request.url.path, method=request.method).exception(
        "Unhandled exception while processing request"
    )
    return _error_response(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        code="INTERNAL_ERROR",
        message="An unexpected internal error occurred.",
    )


def register_exception_handlers(app: FastAPI) -> None:
    """Attach domain, validation, and fallback exception handlers to the app."""
    app.add_exception_handler(AppException, app_exception_handler)
    app.add_exception_handler(RequestValidationError, validation_exception_handler)
    app.add_exception_handler(Exception, unhandled_exception_handler)
