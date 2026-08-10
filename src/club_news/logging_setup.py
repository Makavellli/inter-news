"""Structured logging with secret redaction and run context support."""

from __future__ import annotations

import logging
from collections.abc import MutableMapping
from typing import Any, cast

import structlog

from club_news.config.redaction import redact


class RedactLogProcessor:
    """Structlog processor that redacts secret-looking keys in every event."""

    def __call__(
        self,
        _logger: Any,
        _method_name: str,
        event_dict: MutableMapping[str, Any],
    ) -> MutableMapping[str, Any]:
        return cast(MutableMapping[str, Any], redact(event_dict, "event"))


def configure_logging(
    level: str = "INFO",
    *,
    run_id: str | None = None,
    club_id: str | None = None,
) -> None:
    """Configure structlog with JSON output, redaction and optional context."""
    logging.basicConfig(level=level, format="%(message)s")
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            RedactLogProcessor(),
            structlog.processors.format_exc_info,
            structlog.processors.JSONRenderer(ensure_ascii=False),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(int(logging.getLevelName(level))),
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=True,
    )
    if run_id is not None:
        structlog.contextvars.bind_contextvars(run_id=run_id)
    if club_id is not None:
        structlog.contextvars.bind_contextvars(club_id=club_id)


def get_logger(name: str = "club_news") -> Any:
    """Return a configured structlog logger."""
    return structlog.get_logger(name)
