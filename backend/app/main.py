"""FastAPI application entrypoint."""

from __future__ import annotations

import logging
import time

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.core.config import get_settings
from app.core.errors import problem_details, register_exception_handlers
from app.db.session import SessionLocal, check_database_connection
from app.observability.logging import clear_log_context, configure_logging, set_log_context
from app.observability.otel import get_current_trace_ids, new_request_id, start_span
from app.routers import auth as auth_router

settings = get_settings()
configure_logging(settings.log_level)
logger = logging.getLogger(__name__)

app = FastAPI(title=settings.app_name)
register_exception_handlers(app)
app.include_router(auth_router.router)


@app.middleware("http")
async def request_context_middleware(request: Request, call_next):  # type: ignore[no-untyped-def]
    """Attach request/trace/span IDs and emit a safe structured access log."""
    request_id = request.headers.get("X-Request-ID") or new_request_id()
    request.state.request_id = request_id
    start = time.perf_counter()

    with start_span(
        "http.request",
        attributes={"http.method": request.method, "http.route": request.url.path},
    ):
        trace_ids = get_current_trace_ids()
        request.state.trace_id = trace_ids.get("trace_id", "")
        request.state.span_id = trace_ids.get("span_id", "")
        set_log_context(
            request_id=request_id,
            trace_id=request.state.trace_id,
            span_id=request.state.span_id,
        )
        try:
            response = await call_next(request)
        except Exception:
            # Exception handlers will format the response; log safely here.
            logger.exception(
                "request_failed",
                extra={
                    "event": "request_failed",
                    "method": request.method,
                    "path": request.url.path,
                },
            )
            clear_log_context()
            raise

        duration_ms = round((time.perf_counter() - start) * 1000, 3)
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
                "path": request.url.path,
                "status_code": response.status_code,
            },
        )
        # Avoid logging bodies/headers; duration can be useful but keep minimal in message.
        _ = duration_ms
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
