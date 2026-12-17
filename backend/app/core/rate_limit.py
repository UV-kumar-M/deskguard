"""Thread-safe per-user sliding-window rate limiter."""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque

from fastapi import Depends, HTTPException, Request

from app.core.config import Settings, get_settings
from app.core.rbac import get_current_user
from app.db.models import User


class SlidingWindowRateLimiter:
    """In-memory sliding-window limiter keyed by user identity."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._events: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str, *, limit: int, window_seconds: int) -> tuple[bool, int]:
        """Return (allowed, retry_after_seconds)."""
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            bucket = self._events[key]
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= limit:
                oldest = bucket[0]
                retry_after = max(1, int(window_seconds - (now - oldest) + 0.999))
                return False, retry_after
            bucket.append(now)
            return True, 0

    def reset(self) -> None:
        """Clear all tracked events (test helper)."""
        with self._lock:
            self._events.clear()


rate_limiter = SlidingWindowRateLimiter()


def enforce_user_rate_limit(
    request: Request,
    current_user: User = Depends(get_current_user),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> None:
    """FastAPI dependency that enforces per-user rate limiting."""
    key = f"user:{current_user.id}"
    allowed, retry_after = rate_limiter.check(
        key,
        limit=settings.rate_limit_requests,
        window_seconds=settings.rate_limit_window_seconds,
    )
    if allowed:
        return

    # Store retry-after on request state for middleware/handlers if needed.
    request.state.retry_after_seconds = retry_after
    raise HTTPException(
        status_code=429,
        detail={
            "detail": "Rate limit exceeded. Please retry later.",
            "code": "rate_limited",
            "retry_after_seconds": retry_after,
        },
        headers={"Retry-After": str(retry_after)},
    )
