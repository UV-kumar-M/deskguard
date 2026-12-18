"""FastAPI application entrypoint."""

from __future__ import annotations

import logging
import re
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.core.config import get_settings
from app.core.errors import problem_details, register_exception_handlers
from app.db.session import SessionLocal, check_database_connection
from app.observability.logging import (
    clear_log_context,
    configure_logging,
    set_log_context,
    set_log_metadata,
)
from app.observability.metrics import daily_metrics
from app.observability.otel import (
    configure_otel,
    get_current_trace_ids,
    new_request_id,
    shutdown_otel,
    start_span,
)
from app.routers import admin as admin_router
from app.routers import auth as auth_router
from app.routers import chat as chat_router
from app.routers import metrics as metrics_router
from app.routers import tickets as tickets_router

settings = get_settings()
configure_logging(settings.log_level)
logger = logging.getLogger(__name__)
_REQUEST_ID_RE = re.compile(r"^[0-9a-fA-F]{32}$")
_STATIC_ROUTES = frozenset(
    {
        "/health",
        "/metrics/summary",
        "/api/auth/login",
        "/api/auth/me",
        "/api/tickets",
        "/api/chat",
        "/api/chat/approve",
    }
)


def _safe_route(path: str) -> str:
    """Return a route template, never a caller-controlled path, for telemetry."""
    if path in _STATIC_ROUTES:
        return path
    if re.fullmatch(r"/api/tickets/TKT-\d+", path):
        return "/api/tickets/{ticket_code}"
    if re.fullmatch(r"/api/admin/tickets/TKT-\d+/decision", path):
        return "/api/admin/tickets/{ticket_code}/decision"
    if path.startswith("/api/"):
        return "/api/{unmatched}"
    return "/unmatched"


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Run offline-safe startup tasks: migrations + idempotent seed."""
    configure_otel(settings)
    # Alembic migrations are the source of truth; tests create metadata directly.
    try:
        from alembic.config import Config

        from alembic import command
        from app.ai.rag.ingest import ingest_policy_docs
        from app.db.seed import seed_demo_data

        backend_dir = Path(__file__).resolve().parents[1]
        alembic_cfg = Config(str(backend_dir / "alembic.ini"))
        alembic_cfg.set_main_option("script_location", str(backend_dir / "alembic"))
        alembic_cfg.set_main_option("sqlalchemy.url", settings.database_url)
        command.upgrade(alembic_cfg, "head")
        # Alembic's logging config replaces root handlers; restore JSON logging.
        configure_logging(settings.log_level)
        with SessionLocal() as db:
            seed_demo_data(db, settings)
        # Content-hash sync is idempotent; parse-only and instant when offline.
        ingest_policy_docs(settings)
    except Exception:
        # Startup must fail closed: do not serve an uninitialized app.
        logger.exception("startup_failed")
        raise
    try:
        yield
    finally:
        shutdown_otel()


app = FastAPI(title=settings.app_name, lifespan=lifespan)
register_exception_handlers(app)
app.include_router(auth_router.router)
app.include_router(tickets_router.router)
app.include_router(chat_router.router)
app.include_router(admin_router.router)
app.include_router(metrics_router.router)


@app.middleware("http")
async def request_context_middleware(request: Request, call_next):  # type: ignore[no-untyped-def]
    """Attach request/trace/span IDs, record metrics, and emit safe access logs."""
    supplied_request_id = request.headers.get("X-Request-ID", "")
    request_id = (
        supplied_request_id
        if _REQUEST_ID_RE.fullmatch(supplied_request_id)
        else new_request_id()
    )
    request.state.request_id = request_id
    request.state.log_metadata = {}
    start = time.perf_counter()
    safe_route = _safe_route(request.url.path)

    with start_span(
        "http.request",
        attributes={
            "http.method": request.method,
            "http.route": safe_route,
            "deskguard.request_id": request_id,
            "deskguard.prompt_version": settings.prompt_version,
            "deskguard.model_used": "",
            "deskguard.fallback_used": False,
        },
    ) as request_span:
        trace_ids = get_current_trace_ids()
        request.state.trace_id = trace_ids.get("trace_id", "")
        request.state.span_id = trace_ids.get("span_id", "")
        set_log_context(
            request_id=request_id,
            trace_id=request.state.trace_id,
            span_id=request.state.span_id,
            prompt_version=settings.prompt_version,
        )
        status_code = 500
        provider: str | None = None
        try:
            response = await call_next(request)
            status_code = response.status_code
        except Exception:
            logger.exception(
                "request_failed",
                extra={
                    "event": "request_failed",
                    "method": request.method,
                    "path": safe_route,
                },
            )
            clear_log_context()
            raise
        finally:
            duration_ms = round((time.perf_counter() - start) * 1000, 3)
            metadata = request.state.log_metadata
            model_used = str(metadata.get("model_used", ""))
            fallback_used = bool(metadata.get("fallback_used", False))
            prompt_version = str(metadata.get("prompt_version", settings.prompt_version))
            request_span.set_attribute("deskguard.prompt_version", prompt_version)
            request_span.set_attribute("deskguard.model_used", model_used)
            request_span.set_attribute("deskguard.fallback_used", fallback_used)
            request_span.set_attribute("deskguard.latency_ms", duration_ms)
            set_log_metadata(
                prompt_version=prompt_version,
                model_used=model_used,
                fallback_used=fallback_used,
                latency_ms=duration_ms,
            )
            if not getattr(request.state, "metrics_recorded", False):
                daily_metrics.record_request(
                    latency_ms=duration_ms,
                    is_error=status_code >= 400,
                    provider=provider,
                )

        response.headers["X-Request-ID"] = request_id
        if request.state.trace_id:
            response.headers["X-Trace-ID"] = request.state.trace_id
        if request.state.span_id:
            response.headers["X-Span-ID"] = request.state.span_id
        logger.info(
            "request_complete",
            extra={
                "event": "request_complete",
                "method": request.method,
                "path": safe_route,
                "status_code": status_code,
                **request.state.log_metadata,
                "latency_ms": duration_ms,
            },
        )
        clear_log_context()
        return response


@app.get("/health")
def health() -> JSONResponse:
    """Liveness/readiness check. Returns 200 when DB responds to SELECT 1, else 503."""
    with SessionLocal() as db:
        db_ok = check_database_connection(db)

    if db_ok:
        return JSONResponse(status_code=200, content={"status": "ok", "db": "ok"})

    return problem_details(
        status=503,
        detail="Database health check failed.",
        title="Service Unavailable",
        code="unhealthy",
        instance="/health",
    )
