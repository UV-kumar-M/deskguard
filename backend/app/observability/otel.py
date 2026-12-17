"""OpenTelemetry trace/span helpers with optional OTLP export."""

from __future__ import annotations

import secrets
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any
from uuid import uuid4

from opentelemetry import trace
from opentelemetry.trace import Span, Tracer

from app.core.config import Settings, get_settings

_tracer_name = "deskguard"
_provider_lock = threading.Lock()
_provider: Any | None = None


def _http_traces_endpoint(endpoint: str) -> str:
    """Resolve the OTLP/HTTP base URL to the standard traces endpoint."""
    normalized = endpoint.rstrip("/")
    return normalized if normalized.endswith("/v1/traces") else f"{normalized}/v1/traces"


def is_otel_enabled() -> bool:
    """Return whether OTLP export is configured and safe to enable."""
    settings = get_settings()
    return bool(
        settings.otel_exporter_otlp_endpoint.strip()
        and not settings.offline_mode
        and settings.app_env != "test"
    )


def configure_otel(settings: Settings | None = None) -> bool:
    """Install an OTLP batch exporter, retaining the SDK's no-op default offline."""
    global _provider

    settings = settings or get_settings()
    endpoint = settings.otel_exporter_otlp_endpoint.strip()
    if not endpoint or settings.offline_mode or settings.app_env == "test":
        return False

    with _provider_lock:
        if _provider is not None:
            return True

        normalized_endpoint = endpoint.rstrip("/")
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor

        if normalized_endpoint.endswith(":4318") or normalized_endpoint.endswith("/v1/traces"):
            from opentelemetry.exporter.otlp.proto.http.trace_exporter import (
                OTLPSpanExporter,
            )

            exporter = OTLPSpanExporter(endpoint=_http_traces_endpoint(normalized_endpoint))
        else:
            from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import (
                OTLPSpanExporter,
            )

            exporter = OTLPSpanExporter(
                endpoint=normalized_endpoint,
                insecure=normalized_endpoint.lower().startswith("http://"),
            )

        provider = TracerProvider(
            resource=Resource.create({"service.name": "deskguard-api"})
        )
        provider.add_span_processor(BatchSpanProcessor(exporter))
        trace.set_tracer_provider(provider)
        _provider = provider
        return True


def shutdown_otel() -> None:
    """Flush and close the optional exporter during application shutdown."""
    if _provider is not None:
        _provider.shutdown()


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
    """Start a span (no-op unless an OTLP exporter was configured)."""
    tracer = get_tracer()
    with tracer.start_as_current_span(name) as span:
        if attributes:
            for key, value in attributes.items():
                span.set_attribute(key, value)
        yield span
