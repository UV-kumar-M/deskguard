"""IT admin ticket decision routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.core.rbac import require_roles
from app.db.models import User, UserRole
from app.db.session import get_db
from app.schemas.tickets import TicketDecisionRequest, TicketDetail
from app.services.ticket_service import decide_ticket

router = APIRouter(prefix="/api/admin/tickets", tags=["admin"])


@router.post("/{ticket_code}/decision", response_model=TicketDetail)
def decide_ticket_endpoint(
    ticket_code: str,
    payload: TicketDecisionRequest,
    request: Request,
    current_user: User = Depends(require_roles(UserRole.IT_AGENT.value)),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> TicketDetail:
    ticket = decide_ticket(
        db,
        current_user=current_user,
        ticket_code=ticket_code,
        payload=payload,
        request_id=getattr(request.state, "request_id", None),
        trace_id=getattr(request.state, "trace_id", None),
        span_id=getattr(request.state, "span_id", None),
    )
    return TicketDetail.model_validate(ticket)
