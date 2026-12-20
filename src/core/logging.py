"""Structured application logging powered by Loguru."""

from __future__ import annotations

import logging
import sys
from pathlib import Path
from typing import Any, Optional

from loguru import logger

_CONSOLE_FORMAT = (
    "<green>{time:YYYY-MM-DD HH:mm:ss}</green> | "
    "<level>{level: <8}</level> | "
    "<cyan>{extra[logger_name]}</cyan> | "
    "<level>{message}</level>"
)
_FILE_FORMAT = (
    "{time:YYYY-MM-DD HH:mm:ss.SSS} | "
    "{level: <8} | "
    "{extra[logger_name]} | "
    "{message} | {extra}"
)
_NOISY_LOGGERS = ("uvicorn.access", "httpx", "httpcore")


class _InterceptHandler(logging.Handler):
    """Route standard-library logging records through Loguru."""

    def emit(self, record: logging.LogRecord) -> None:
        """Forward a stdlib LogRecord to Loguru preserving level and caller."""
        try:
            level: Any = logger.level(record.levelname).name
        except ValueError:
            level = record.levelno

        frame = logging.currentframe()
        depth = 2
        while frame is not None and frame.f_code.co_filename == logging.__file__:
            frame = frame.f_back
            depth += 1

        logger.bind(logger_name=record.name).opt(
            depth=depth,
            exception=record.exc_info,
        ).log(level, record.getMessage())


def _intercept_stdlib_logging(level: str) -> None:
    """Redirect root and common third-party stdlib loggers into Loguru."""
    handler = _InterceptHandler()
    logging.basicConfig(handlers=[handler], level=level, force=True)

    for noisy_name in _NOISY_LOGGERS:
        noisy_logger = logging.getLogger(noisy_name)
        noisy_logger.setLevel(max(logging.getLevelName(level), logging.WARNING))


def _ensure_default_extra(record: dict[str, Any]) -> None:
    """Ensure `logger_name` always exists so format strings never fail."""
    record["extra"].setdefault("logger_name", record["name"])


def configure_logging(
    level: str = "INFO",
    log_format: str = "console",
    service_name: str = "app",
    log_dir: str = "logs",
    rotation: str = "10 MB",
    retention: str = "14 days",
    compression: Optional[str] = "zip",
) -> None:
    """
    Configure Loguru console and rotating file sinks inside `log_dir`.

    Args:
        level: Minimum log level (DEBUG, INFO, WARNING, ERROR, CRITICAL).
        log_format: Output mode ('console' for readable text, 'json' for serialized JSON).
        service_name: Log filename prefix (creates `<service_name>.log` and `<service_name>_error.log`).
        log_dir: Directory where log files are stored.
        rotation: File rotation policy (e.g., '10 MB', '1 day').
        retention: File retention policy (e.g., '14 days').
        compression: Compression format for rotated logs (e.g., 'zip'), or None to disable.
    """
    normalized_level = level.upper()
    use_json = log_format.lower() == "json"
    safe_service = service_name.strip().lower().replace(" ", "_") or "app"

    log_path = Path(log_dir)
    log_path.mkdir(parents=True, exist_ok=True)

    logger.remove()
    logger.configure(patcher=_ensure_default_extra)

    # Stdout sink (console or JSON).
    logger.add(
        sys.stdout,
        level=normalized_level,
        format=_CONSOLE_FORMAT if not use_json else "{message}",
        colorize=not use_json,
        serialize=use_json,
        enqueue=True,
        backtrace=False,
        diagnose=False,
    )

    # Rotating application log file.
    logger.add(
        log_path / f"{safe_service}.log",
        level=normalized_level,
        format=_FILE_FORMAT if not use_json else "{message}",
        serialize=use_json,
        rotation=rotation,
        retention=retention,
        compression=compression,
        encoding="utf-8",
        enqueue=True,
        backtrace=True,
        diagnose=False,
    )

    # Dedicated rotating error log file.
    logger.add(
        log_path / f"{safe_service}_error.log",
        level="ERROR",
        format=_FILE_FORMAT if not use_json else "{message}",
        serialize=use_json,
        rotation=rotation,
        retention=retention,
        compression=compression,
        encoding="utf-8",
        enqueue=True,
        backtrace=True,
        diagnose=False,
    )

    _intercept_stdlib_logging(normalized_level)

    logger.bind(logger_name="logging").info(
        "Loguru configured for {} (level={}, format={}, log_dir={})",
        safe_service,
        normalized_level,
        log_format.lower(),
        str(log_path),
    )


def get_logger(name: str) -> Any:
    """Return a Loguru logger bound with the given module name."""
    return logger.bind(logger_name=name)
