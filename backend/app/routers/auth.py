"""Authentication routes."""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.rate_limit import enforce_user_rate_limit
from app.core.rbac import get_current_user
from app.core.security import create_access_token, verify_password
from app.db.models import AuditLog, AuditOutcome, User
from app.db.session import get_db
from app.schemas.auth import LoginRequest, LoginResponse, UserPublic

router = APIRouter(prefix="/api/auth", tags=["auth"])
logger = logging.getLogger(__name__)


def _safe_audit(
    db: Session,
    *,
    actor_id: int | None,
    action: str,
    outcome: AuditOutcome,
    request: Request,
    target_type: str | None = None,
    target_id: str | None = None,
) -> None:
    trace_id = getattr(request.state, "trace_id", None)
    span_id = getattr(request.state, "span_id", None)
    request_id = getattr(request.state, "request_id", None)
    db.add(
        AuditLog(
            actor_id=actor_id,
            action=action,
            target_type=target_type,
            target_id=target_id,
            outcome=outcome.value,
            detail_json=None,
            trace_id=trace_id,
            span_id=span_id,
            request_id=request_id,
        )
    )


@router.post("/login", response_model=LoginResponse)
def login(
    payload: LoginRequest,
    request: Request,
    db: Session = Depends(get_db),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> LoginResponse:
    """Authenticate a user and return a JWT."""
    email = payload.email.lower().strip()
    user = db.query(User).filter(User.email == email).one_or_none()

    # Do not log passwords or tokens. Use generic failure detail to avoid account enumeration.
    invalid_exc = HTTPException(
        status_code=401,
        detail={"detail": "Invalid email or password.", "code": "invalid_credentials"},
    )

    if user is None:
        _safe_audit(
            db,
            actor_id=None,
            action="login_failure",
            outcome=AuditOutcome.DENIED,
            request=request,
        )
        db.commit()
        logger.info("login_failure", extra={"event": "login_failure"})
        raise invalid_exc

    if not verify_password(payload.password, user.password_hash):
        _safe_audit(
            db,
            actor_id=user.id,
            action="login_failure",
            outcome=AuditOutcome.DENIED,
            request=request,
            target_type="user",
            target_id=str(user.id),
        )
        db.commit()
        logger.info("login_failure", extra={"event": "login_failure"})
        raise invalid_exc

    _safe_audit(
        db,
        actor_id=user.id,
        action="login_success",
        outcome=AuditOutcome.SUCCESS,
        request=request,
        target_type="user",
        target_id=str(user.id),
    )
    db.commit()

    token = create_access_token(subject=user.id, expires_minutes=settings.jwt_expire_minutes)
    return LoginResponse(access_token=token, user=UserPublic.model_validate(user))


@router.get("/me", response_model=UserPublic)
def me(
    _: None = Depends(enforce_user_rate_limit),  # noqa: B008
    current_user: User = Depends(get_current_user),  # noqa: B008
) -> UserPublic:
    """Return the currently authenticated user."""
    return UserPublic.model_validate(current_user)
