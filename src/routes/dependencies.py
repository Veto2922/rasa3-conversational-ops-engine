"""Shared FastAPI dependency providers for route handlers."""

from __future__ import annotations

import httpx
from fastapi import Request


def get_http_client(request: Request) -> httpx.AsyncClient:
    """
    Return the shared ``httpx.AsyncClient`` attached to ``app.state``.

    Using ``app.state`` avoids module-level globals and makes overriding the
    client trivial in endpoint tests via ``app.dependency_overrides``.
    """
    client: httpx.AsyncClient = request.app.state.http_client
    return client


