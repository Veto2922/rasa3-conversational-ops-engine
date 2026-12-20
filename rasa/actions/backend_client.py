"""HTTP client for communicating with the FastAPI shoes operations backend."""

from __future__ import annotations

import logging
import os
from typing import Any, Dict, List, Optional

import httpx

logger = logging.getLogger(__name__)

DEFAULT_BACKEND_BASE_URL = "http://localhost:8000"
DEFAULT_API_PREFIX = "/api/v1"
DEFAULT_TIMEOUT_SECONDS = 10.0


class BackendClientError(Exception):
    """Base exception raised when calling the FastAPI backend fails."""

    def __init__(
        self,
        message: str,
        *,
        status_code: Optional[int] = None,
        error_code: Optional[str] = None,
    ) -> None:
        """
        Initialize a backend client error.

        Args:
            message: Human-readable error message.
            status_code: Optional HTTP status code returned by the backend.
            error_code: Optional machine-readable backend error code.
        """
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.error_code = error_code


class BackendUnavailableError(BackendClientError):
    """Raised when the FastAPI backend is unreachable, times out, or returns 5xx."""


class BackendAPIError(BackendClientError):
    """Raised when the FastAPI backend returns a 4xx domain/validation error."""


def _extract_error_details(response: httpx.Response) -> tuple:
    """Extract ``(error_code, message)`` from the standard API error envelope."""
    try:
        payload = response.json()
    except ValueError:
        return None, response.text or f"HTTP {response.status_code}"

    if isinstance(payload, dict):
        error_obj = payload.get("error")
        if isinstance(error_obj, dict):
            return error_obj.get("code"), str(
                error_obj.get("message") or f"HTTP {response.status_code}"
            )
    return None, f"HTTP {response.status_code}"


class BackendClient:
    """Async HTTP client wrapping the FastAPI orders and returns endpoints."""

    def __init__(
        self,
        base_url: Optional[str] = None,
        timeout_seconds: Optional[float] = None,
        api_prefix: str = DEFAULT_API_PREFIX,
    ) -> None:
        """
        Initialize the backend client.

        Args:
            base_url: FastAPI base URL (defaults to ``BACKEND_BASE_URL`` env var).
            timeout_seconds: Request timeout in seconds (defaults to
                ``BACKEND_API_TIMEOUT_SECONDS`` env var).
            api_prefix: API version path prefix (defaults to ``/api/v1``).
        """
        resolved_base = (
            base_url or os.getenv("BACKEND_BASE_URL") or DEFAULT_BACKEND_BASE_URL
        )
        self._base_url = resolved_base.strip().rstrip("/")
        self._api_prefix = "/" + api_prefix.strip("/")
        if timeout_seconds is None:
            env_timeout = os.getenv("BACKEND_API_TIMEOUT_SECONDS")
            self._timeout_seconds = (
                float(env_timeout) if env_timeout else DEFAULT_TIMEOUT_SECONDS
            )
        else:
            self._timeout_seconds = timeout_seconds

    async def _request(
        self,
        method: str,
        path: str,
        *,
        params: Optional[Dict[str, Any]] = None,
        json_body: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Execute an HTTP request against FastAPI and normalize errors."""
        url = f"{self._base_url}{self._api_prefix}{path}"
        try:
            async with httpx.AsyncClient(timeout=self._timeout_seconds) as client:
                response = await client.request(
                    method,
                    url,
                    params=params,
                    json=json_body,
                )
        except httpx.HTTPError as exc:
            logger.warning("Backend request %s %s failed: %s", method, url, exc)
            raise BackendUnavailableError(
                "Could not reach the backend service."
            ) from exc

        if response.status_code >= 500:
            code, message = _extract_error_details(response)
            logger.error(
                "Backend server error %s on %s %s: %s",
                response.status_code,
                method,
                url,
                message,
            )
            raise BackendUnavailableError(
                message,
                status_code=response.status_code,
                error_code=code,
            )

        if response.status_code >= 400:
            code, message = _extract_error_details(response)
            raise BackendAPIError(
                message,
                status_code=response.status_code,
                error_code=code,
            )

        try:
            data = response.json()
        except ValueError as exc:
            raise BackendUnavailableError(
                "Backend returned an invalid JSON response.",
                status_code=response.status_code,
            ) from exc

        if not isinstance(data, dict):
            raise BackendUnavailableError(
                "Backend returned an unexpected response payload.",
                status_code=response.status_code,
            )
        return data

    async def list_shoes(
        self,
        *,
        name: Optional[str] = None,
        size: Optional[float] = None,
        in_stock: bool = False,
    ) -> List[Dict[str, Any]]:
        """Query ``GET /api/v1/orders/shoes`` and return catalog SKU items."""
        params: Dict[str, Any] = {}
        if name is not None:
            params["name"] = name
        if size is not None:
            params["size"] = size
        if in_stock:
            params["in_stock"] = "true"

        data = await self._request("GET", "/orders/shoes", params=params or None)
        items = data.get("items", [])
        return items if isinstance(items, list) else []

    async def create_order(
        self,
        *,
        shoe_model: str,
        size: float,
        customer_name: str,
    ) -> Dict[str, Any]:
        """Submit ``POST /api/v1/orders`` and return the created order payload."""
        return await self._request(
            "POST",
            "/orders",
            json_body={
                "shoe_model": shoe_model,
                "size": size,
                "customer_name": customer_name,
            },
        )

    async def get_order(self, order_code: str) -> Dict[str, Any]:
        """Fetch ``GET /api/v1/orders/{order_code}`` including eligibility flags."""
        normalized = order_code.strip().upper()
        return await self._request("GET", f"/orders/{normalized}")

    async def create_return(
        self,
        *,
        order_code: str,
        reason: str,
    ) -> Dict[str, Any]:
        """Submit ``POST /api/v1/returns`` and return the created return payload."""
        return await self._request(
            "POST",
            "/returns",
            json_body={
                "order_code": order_code.strip().upper(),
                "reason": reason.strip(),
            },
        )


def get_default_backend_client() -> BackendClient:
    """Create a ``BackendClient`` configured from runtime environment variables."""
    return BackendClient()
