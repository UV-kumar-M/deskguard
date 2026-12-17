"""Ticket routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.core.rate_limit import enforce_user_rate_limit
from app.core.rbac import get_current_user
from app.db.models import User
from app.db.session import get_db
from app.schemas.tickets import (
    TicketCreateRequest,
    TicketDetail,
    TicketListResponse,
)
from app.services.ticket_service import (
    create_ticket_manual,
    get_ticket_scoped,
    list_tickets,
    validate_ticket_code,
)

router = APIRouter(prefix="/api/tickets", tags=["tickets"])


@router.get("", response_model=TicketListResponse)
def list_tickets_endpoint(
    request: Request,
    status: str = Query(default="ALL"),
    q: str | None = Query(default=None),
    _: None = Depends(enforce_user_rate_limit),  # noqa: B008
    current_user: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> TicketListResponse:
    _ = request
    items, total = list_tickets(db, current_user=current_user, status=status, q=q)
    return TicketListResponse(items=[TicketDetail.model_validate(t) for t in items], total=total)


@router.post("", response_model=TicketDetail, status_code=201)
def create_ticket_endpoint(
    payload: TicketCreateRequest,
    request: Request,
    _: None = Depends(enforce_user_rate_limit),  # noqa: B008
    current_user: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> TicketDetail:
    ticket = create_ticket_manual(
        db,
        current_user=current_user,
        payload=payload,
        request_id=getattr(request.state, "request_id", None),
        trace_id=getattr(request.state, "trace_id", None),
        span_id=getattr(request.state, "span_id", None),
    )
    return TicketDetail.model_validate(ticket)


@router.get("/{ticket_code}", response_model=TicketDetail)
def get_ticket_endpoint(
    ticket_code: str,
    _: None = Depends(enforce_user_rate_limit),  # noqa: B008
    current_user: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> TicketDetail:
    validate_ticket_code(ticket_code)
    ticket = get_ticket_scoped(db, current_user=current_user, ticket_code=ticket_code)
    return TicketDetail.model_validate(ticket)
