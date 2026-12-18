"""Ticket service: scoped queries and admin decisions."""

from __future__ import annotations

import re
from typing import Any

from fastapi import HTTPException
from sqlalchemy import Select, func, or_, select
from sqlalchemy.orm import Session, joinedload

from app.db.models import AuditLog, AuditOutcome, Ticket, TicketStatus, User, UserRole
from app.schemas.tickets import TicketCreateRequest, TicketDecisionRequest

TICKET_CODE_RE = re.compile(r"^TKT-\d+$")


def _problem(
    status: int,
    detail: str,
    code: str,
    *,
    errors: list[dict[str, Any]] | None = None,
) -> HTTPException:
    payload: dict[str, Any] = {"detail": detail, "code": code}
    if errors is not None:
        payload["errors"] = errors
    return HTTPException(status_code=status, detail=payload)


def validate_ticket_code(ticket_code: str) -> str:
    if not TICKET_CODE_RE.fullmatch(ticket_code):
        raise _problem(
            422,
            "ticket_code must match ^TKT-\\d+$.",
            "validation_error",
            errors=[
                {
                    "field": "path.ticket_code",
                    "message": "Invalid ticket code format.",
                    "type": "value_error",
                }
            ],
        )
    return ticket_code


def _audit(
    db: Session,
    *,
    actor_id: int | None,
    action: str,
    outcome: AuditOutcome,
    target_type: str | None = None,
    target_id: str | None = None,
    request_id: str | None = None,
    trace_id: str | None = None,
    span_id: str | None = None,
) -> None:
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


def _scoped_query(current_user: User) -> Select[tuple[Ticket]]:
    stmt = select(Ticket).options(joinedload(Ticket.requester))
    if current_user.role == UserRole.EMPLOYEE.value:
        stmt = stmt.where(Ticket.requester_id == current_user.id)
    return stmt


def list_tickets(
    db: Session,
    *,
    current_user: User,
    status: str = "ALL",
    q: str | None = None,
) -> tuple[list[Ticket], int]:
    allowed = {"ALL", *[s.value for s in TicketStatus]}
    if status not in allowed:
        raise _problem(
            400,
            "Invalid status filter.",
            "invalid_query",
            errors=[
                {
                    "field": "query.status",
                    "message": f"Allowed values: {sorted(allowed)}",
                    "type": "value_error",
                }
            ],
        )

    stmt = _scoped_query(current_user)
    if status != "ALL":
        stmt = stmt.where(Ticket.status == status)

    if q:
        escaped = q.lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        like = f"%{escaped}%"
        requester_email = select(User.email).where(User.id == Ticket.requester_id).scalar_subquery()
        stmt = stmt.where(
            or_(
                func.lower(Ticket.ticket_code).like(like, escape="\\"),
                func.lower(Ticket.title).like(like, escape="\\"),
                func.lower(Ticket.category).like(like, escape="\\"),
                func.lower(requester_email).like(like, escape="\\"),
            )
        )

    stmt = stmt.order_by(Ticket.created_at.desc(), Ticket.id.desc())
    items = list(db.scalars(stmt).all())
    return items, len(items)


def get_ticket_scoped(db: Session, *, current_user: User, ticket_code: str) -> Ticket:
    ticket_code = validate_ticket_code(ticket_code)
    stmt = _scoped_query(current_user).where(Ticket.ticket_code == ticket_code)
    ticket = db.scalar(stmt)
    if ticket is None:
        # Non-disclosing 404 for missing or cross-user.
        raise _problem(404, "Ticket not found.", "not_found")
    return ticket


def _next_ticket_code(db: Session) -> str:
    # Find max numeric suffix among TKT-<n> codes.
    codes = list(db.scalars(select(Ticket.ticket_code)).all())
    max_n = 100
    for code in codes:
        m = re.fullmatch(r"TKT-(\d+)", code)
        if m:
            max_n = max(max_n, int(m.group(1)))
    return f"TKT-{max_n + 1}"


def create_ticket_manual(
    db: Session,
    *,
    current_user: User,
    payload: TicketCreateRequest,
    request_id: str | None = None,
    trace_id: str | None = None,
    span_id: str | None = None,
) -> Ticket:
    ticket = Ticket(
        ticket_code=_next_ticket_code(db),
        requester_id=current_user.id,
        title=payload.title,
        description=payload.description,
        category=payload.category.value,
        priority=payload.priority.value,
        status=TicketStatus.PENDING_APPROVAL.value,
    )
    db.add(ticket)
    db.flush()
    _audit(
        db,
        actor_id=current_user.id,
        action="ticket_created",
        outcome=AuditOutcome.SUCCESS,
        target_type="ticket",
        target_id=ticket.ticket_code,
        request_id=request_id,
        trace_id=trace_id,
        span_id=span_id,
    )
    db.commit()
    db.refresh(ticket)
    return ticket


def decide_ticket(
    db: Session,
    *,
    current_user: User,
    ticket_code: str,
    payload: TicketDecisionRequest,
    request_id: str | None = None,
    trace_id: str | None = None,
    span_id: str | None = None,
) -> Ticket:
    ticket_code = validate_ticket_code(ticket_code)
    ticket = db.scalar(
        select(Ticket)
        .options(joinedload(Ticket.requester))
        .where(Ticket.ticket_code == ticket_code)
    )
    if ticket is None:
        raise _problem(404, "Ticket not found.", "not_found")

    if ticket.status != TicketStatus.PENDING_APPROVAL.value:
        _audit(
            db,
            actor_id=current_user.id,
            action="ticket_decided",
            outcome=AuditOutcome.CONFLICT,
            target_type="ticket",
            target_id=ticket.ticket_code,
            request_id=request_id,
            trace_id=trace_id,
            span_id=span_id,
        )
        db.commit()
        raise _problem(409, "Ticket has already been decided.", "conflict")

    from app.db.models import utc_now

    ticket.status = payload.decision
    ticket.resolution_note = payload.resolution_note
    ticket.decided_by_id = current_user.id
    ticket.decided_at = utc_now()
    ticket.updated_at = utc_now()
    _audit(
        db,
        actor_id=current_user.id,
        action="ticket_decided",
        outcome=AuditOutcome.SUCCESS,
        target_type="ticket",
        target_id=ticket.ticket_code,
        request_id=request_id,
        trace_id=trace_id,
        span_id=span_id,
    )
    db.commit()
    db.refresh(ticket)
    return ticket
