"""Operations metrics routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.core.rbac import require_roles
from app.db.models import User, UserRole
from app.observability.metrics import MetricsSummary, daily_metrics

router = APIRouter(tags=["metrics"])


@router.get("/metrics/summary", response_model=MetricsSummary)
def metrics_summary(
    _current_user: User = Depends(require_roles(UserRole.IT_AGENT.value)),  # noqa: B008
) -> MetricsSummary:
    """Return current-day operational metrics (IT agents only)."""
    return daily_metrics.summary()
