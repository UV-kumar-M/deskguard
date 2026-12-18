"""Structured JSON logging with request/trace/span context."""

from __future__ import annotations

import json
import logging
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

from opentelemetry import trace

_request_id_ctx: ContextVar[str] = ContextVar("request_id", default="")
_trace_id_ctx: ContextVar[str] = ContextVar("trace_id", default="")
_span_id_ctx: ContextVar[str] = ContextVar("span_id", default="")
_prompt_version_ctx: ContextVar[str] = ContextVar("prompt_version", default="")
_model_used_ctx: ContextVar[str] = ContextVar("model_used", default="")
_fallback_used_ctx: ContextVar[bool] = ContextVar("fallback_used", default=False)
_latency_ms_ctx: ContextVar[float] = ContextVar("latency_ms", default=0.0)


def set_log_context(
    *,
    request_id: str = "",
    trace_id: str = "",
    span_id: str = "",
    prompt_version: str = "",
    model_used: str = "",
    fallback_used: bool = False,
    latency_ms: float = 0.0,
) -> None:
    _request_id_ctx.set(request_id)
    _trace_id_ctx.set(trace_id)
    _span_id_ctx.set(span_id)
    _prompt_version_ctx.set(prompt_version)
    _model_used_ctx.set(model_used)
    _fallback_used_ctx.set(fallback_used)
    _latency_ms_ctx.set(latency_ms)


def set_log_metadata(
    *,
    prompt_version: str,
    model_used: str,
    fallback_used: bool,
    latency_ms: float,
) -> None:
    """Set safe assistant metadata for logs emitted in the current request context."""
    _prompt_version_ctx.set(prompt_version)
    _model_used_ctx.set(model_used)
    _fallback_used_ctx.set(fallback_used)
    _latency_ms_ctx.set(latency_ms)


def clear_log_context() -> None:
    _request_id_ctx.set("")
    _trace_id_ctx.set("")
    _span_id_ctx.set("")
    _prompt_version_ctx.set("")
    _model_used_ctx.set("")
    _fallback_used_ctx.set(False)
    _latency_ms_ctx.set(0.0)


def get_log_context() -> dict[str, str]:
    return {
        "request_id": _request_id_ctx.get(),
        "trace_id": _trace_id_ctx.get(),
        "span_id": _span_id_ctx.get(),
        "prompt_version": _prompt_version_ctx.get(),
        "model_used": _model_used_ctx.get(),
        "fallback_used": str(_fallback_used_ctx.get()).lower(),
        "latency_ms": str(_latency_ms_ctx.get()),
    }


class JsonLogFormatter(logging.Formatter):
    """Minimal JSON formatter for structured logs."""

    def format(self, record: logging.LogRecord) -> str:
        context = get_log_context()
        span_context = trace.get_current_span().get_span_context()
        if span_context.is_valid:
            context["trace_id"] = format(span_context.trace_id, "032x")
            context["span_id"] = format(span_context.span_id, "016x")
        payload: dict[str, Any] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "request_id": context["request_id"],
            "trace_id": context["trace_id"],
            "span_id": context["span_id"],
            "prompt_version": context["prompt_version"],
            "model_used": context["model_used"],
            "fallback_used": context["fallback_used"] == "true",
            "latency_ms": float(context["latency_ms"]),
        }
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
            "model_used",
            "tool",
            "provider_used",
            "fallback_used",
            "latency_ms",
            "finish_reason",
            "prompt_tokens",
            "completion_tokens",
        ):
            value = getattr(record, key, None)
            if value is not None:
                payload[key] = value
        if record.exc_info:
            exception_type = record.exc_info[0]
            if exception_type is not None:
                payload["exception_type"] = exception_type.__name__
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
    for logger_name in ("httpx", "httpcore", "httpx2", "uvicorn.access"):
        logging.getLogger(logger_name).setLevel(logging.WARNING)
