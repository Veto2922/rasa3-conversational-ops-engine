"""SQLAlchemy engine, session factory, and FastAPI database dependency."""

from __future__ import annotations

from functools import lru_cache
from typing import Any, Dict, Generator, Optional

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from src.core.config import get_settings


def create_db_engine(
    database_url: Optional[str] = None,
    *,
    echo: Optional[bool] = None,
) -> Engine:
    """
    Create a configured SQLAlchemy engine.

    Args:
        database_url: Optional SQLAlchemy connection string. Defaults to
            ``Settings.database_url``.
        echo: Optional SQL logging flag. Defaults to ``Settings.debug``.

    Returns:
        Configured SQLAlchemy ``Engine`` instance using 2.0-style semantics.
    """
    settings = get_settings()
    resolved_url = (database_url or settings.database_url).strip()
    if not resolved_url:
        raise ValueError("Database URL must not be empty.")

    resolved_echo = settings.debug if echo is None else echo
    engine_kwargs: Dict[str, Any] = {
        "echo": resolved_echo,
        "pool_pre_ping": True,
        "future": True,
    }
    if resolved_url.startswith("sqlite"):
        engine_kwargs["connect_args"] = {"check_same_thread": False}

    return create_engine(resolved_url, **engine_kwargs)


def create_session_factory(bind: Engine) -> sessionmaker:
    """
    Create a sessionmaker bound to the provided SQLAlchemy engine.

    Args:
        bind: SQLAlchemy engine to bind created sessions to.

    Returns:
        Configured ``sessionmaker`` factory.
    """
    return sessionmaker(
        bind=bind,
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
        future=True,
    )


@lru_cache(maxsize=1)
def get_engine() -> Engine:
    """Return the cached application SQLAlchemy engine."""
    return create_db_engine()


@lru_cache(maxsize=1)
def get_session_factory() -> sessionmaker:
    """Return the cached application session factory."""
    return create_session_factory(get_engine())


engine: Engine = get_engine()
SessionLocal: sessionmaker = get_session_factory()


def get_db() -> Generator[Session, None, None]:
    """
    Yield a scoped SQLAlchemy session for FastAPI dependency injection.

    Rolls back the active transaction if an exception propagates and always
    closes the session when the request finishes.
    """
    session_factory = get_session_factory()
    db: Session = session_factory()
    try:
        yield db
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
