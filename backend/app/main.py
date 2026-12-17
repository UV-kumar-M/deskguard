"""FastAPI application entrypoint (Feature 1 minimal slice)."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.responses import JSONResponse

from app.core.config import get_settings
from app.db.session import SessionLocal, check_database_connection

settings = get_settings()
app = FastAPI(title=settings.app_name)


@app.get("/health")
def health() -> JSONResponse:
    """Liveness/readiness check. Returns 200 when DB responds to SELECT 1, else 503."""
    with SessionLocal() as db:
        db_ok = check_database_connection(db)

    if db_ok:
        return JSONResponse(status_code=200, content={"status": "ok", "db": "ok"})

    problem = {
        "type": "about:blank",
        "title": "Service Unavailable",
        "status": 503,
        "detail": "Database health check failed.",
        "instance": "/health",
        "code": "unhealthy",
    }
    return JSONResponse(
        status_code=503,
        content=problem,
        media_type="application/problem+json",
    )