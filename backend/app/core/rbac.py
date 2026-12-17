"""Role-based access control dependencies."""

from __future__ import annotations

from collections.abc import Callable

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.security import decode_access_token
from app.db.models import User
from app.db.session import get_db

_bearer_scheme = HTTPBearer(auto_error=False)


def _auth_401(detail: str, *, code: str = "auth_required") -> HTTPException:
    return HTTPException(status_code=401, detail={"detail": detail, "code": code})


def _forbidden_403(
    detail: str = "You do not have permission to access this resource.",
) -> HTTPException:
    return HTTPException(status_code=403, detail={"detail": detail, "code": "forbidden"})


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> User:
    """Resolve the authenticated user from a Bearer JWT. Fail closed."""
    if credentials is None or not credentials.credentials:
        raise _auth_401("Authentication is required.")

    token = credentials.credentials
    try:
        payload = decode_access_token(token)
    except jwt.ExpiredSignatureError as exc:
        raise _auth_401("Token has expired.", code="token_expired") from exc
    except (jwt.InvalidTokenError, ValueError) as exc:
        raise _auth_401("Token is invalid.", code="invalid_token") from exc

    subject = payload.get("sub")
    if subject is None:
        raise _auth_401("Token is invalid.", code="invalid_token")
    try:
        user_id = int(subject)
    except (TypeError, ValueError) as exc:
        raise _auth_401("Token is invalid.", code="invalid_token") from exc

    user = db.get(User, user_id)
    if user is None:
        # Fail closed: do not reveal whether user existed.
        raise _auth_401("Authentication failed.", code="auth_required")

    return user


def require_roles(*roles: str) -> Callable[..., User]:
    """Dependency factory enforcing role membership (role always re-read from DB)."""
    allowed = set(roles)

    def _dependency(current_user: User = Depends(get_current_user)) -> User:  # noqa: B008
        if current_user.role not in allowed:
            raise _forbidden_403()
        return current_user

    return _dependency
