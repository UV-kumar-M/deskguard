"""OpenTelemetry trace/span helpers.

Phase 1/2 foundation: safe no-op behavior when OTLP endpoint is unset.
Jaeger/OTLP exporter configuration is added in Phase 5.
"""

from __future__ import annotations

import secrets
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any
from uuid import uuid4

from opentelemetry import trace
from opentelemetry.trace import Span, Tracer

from app.core.config import get_settings

_tracer_name = "deskguard"


def is_otel_enabled() -> bool:
    """Return True only when an OTLP endpoint is configured (Phase 5 exporter)."""
    return bool(get_settings().otel_exporter_otlp_endpoint.strip())


def get_tracer() -> Tracer:
    """Return the global tracer: a safe no-op until a real provider is configured."""
    return trace.get_tracer(_tracer_name)


def new_trace_id() -> str:
    """Create a W3C-compatible 32-hex trace ID for offline correlation."""
    return secrets.token_hex(16)


def new_span_id() -> str:
    """Create a W3C-compatible 16-hex span ID for offline correlation."""
    return secrets.token_hex(8)


def get_current_trace_ids() -> dict[str, str]:
    """Return live OTel IDs, or generated correlation IDs when tracing is a no-op."""
    span = trace.get_current_span()
    ctx = span.get_span_context()
    if ctx is None or not ctx.is_valid:
        return {"trace_id": new_trace_id(), "span_id": new_span_id()}
    return {
        "trace_id": format(ctx.trace_id, "032x"),
        "span_id": format(ctx.span_id, "016x"),
    }


def new_request_id() -> str:
    """Create a request correlation ID."""
    return uuid4().hex


@contextmanager
def start_span(name: str, *, attributes: dict[str, Any] | None = None) -> Iterator[Span]:
    """Start a span (no-op unless a real provider/exporter is configured later)."""
    tracer = get_tracer()
    with tracer.start_as_current_span(name) as span:
        if attributes:
            for key, value in attributes.items():
                span.set_attribute(key, value)
        yield span
