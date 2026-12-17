"""Structured JSON logging with request/trace/span context."""

from __future__ import annotations

import json
import logging
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

_request_id_ctx: ContextVar[str] = ContextVar("request_id", default="")
_trace_id_ctx: ContextVar[str] = ContextVar("trace_id", default="")
_span_id_ctx: ContextVar[str] = ContextVar("span_id", default="")


def set_log_context(*, request_id: str = "", trace_id: str = "", span_id: str = "") -> None:
    _request_id_ctx.set(request_id)
    _trace_id_ctx.set(trace_id)
    _span_id_ctx.set(span_id)


def clear_log_context() -> None:
    _request_id_ctx.set("")
    _trace_id_ctx.set("")
    _span_id_ctx.set("")


def get_log_context() -> dict[str, str]:
    return {
        "request_id": _request_id_ctx.get(),
        "trace_id": _trace_id_ctx.get(),
        "span_id": _span_id_ctx.get(),
    }


class JsonLogFormatter(logging.Formatter):
    """Minimal JSON formatter for structured logs."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        payload.update(get_log_context())
        # Include safe extras when present (never secrets).
        for key in (
            "path",
            "method",
            "status_code",
            "event",
            "status",
            "prompt_version",
            "provider",
            "model",
            "provider_used",
            "model_used",
            "fallback_used",
            "latency_ms",
            "error_excerpt",
        ):
            value = getattr(record, key, None)
            if value is not None:
                payload[key] = value
        if record.exc_info:
            payload["exc_info"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


def configure_logging(level: str = "INFO") -> None:
    """Configure root logger with JSON output (idempotent enough for app startup)."""
    root = logging.getLogger()
    root.setLevel(level.upper())
    handler = logging.StreamHandler()
    handler.setFormatter(JsonLogFormatter())
    # Replace handlers to avoid duplicate logs in reload/test contexts.
    root.handlers = [handler]
    # Prevent third-party HTTP clients from logging full URLs (which may contain secrets).
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
