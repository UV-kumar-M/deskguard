"""Approval service: single-use confirmation gate for ticket creation."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.models import (
    ApprovalStatus,
    AssistantApproval,
    AuditLog,
    AuditOutcome,
    Ticket,
    TicketStatus,
    User,
    utc_now,
)


def _problem(status: int, detail: str, code: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"detail": detail, "code": code})


def _sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def canonical_payload_json(payload: dict[str, Any]) -> str:
    """Stable JSON serialization for hashing/audit."""
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def hash_payload(payload: dict[str, Any]) -> str:
    return _sha256_hex(canonical_payload_json(payload))


def hash_token(token: str) -> str:
    return _sha256_hex(token)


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


@dataclass(frozen=True)
class PendingApprovalResult:
    approval: AssistantApproval
    raw_token: str


def _parse_policy_citation(citation: str | None) -> tuple[str | None, str | None]:
    """Extract (policy_doc, policy_section) from a formatted citation string."""
    raw = (citation or "").strip()
    if not raw:
        return None, None
    section_match = re.search(r"Section\s+(\d+\.\d+)", raw, re.IGNORECASE)
    policy_section = section_match.group(1)[:20] if section_match else None
    doc_part = raw.split(",", 1)[0].strip()
    if section_match and doc_part.lower().startswith("section "):
        doc_part = ""
    policy_doc = doc_part[:255] if doc_part else None
    return policy_doc, policy_section


def _build_ai_summary(
    payload: dict[str, Any], policy_doc: str | None, policy_section: str | None
) -> str:
    """Build a concise deterministic summary for IT reviewers."""
    category = str(payload.get("category", "general")).strip() or "general"
    title = str(payload.get("title", "")).strip()
    summary = (
        f"Assistant-proposed {category} request: {title}"
        if title
        else f"Assistant-proposed {category} request."
    )
    if policy_doc and policy_section:
        summary += f" (Policy: {policy_doc}, Section {policy_section})"
    elif policy_section:
        summary += f" (Policy: Section {policy_section})"
    return summary[:500]


def _next_ticket_code(db: Session) -> str:
    codes = list(db.scalars(select(Ticket.ticket_code)).all())
    max_n = 100
    for code in codes:
        if code.startswith("TKT-"):
            suffix = code.removeprefix("TKT-")
            if suffix.isdigit():
                max_n = max(max_n, int(suffix))
    return f"TKT-{max_n + 1}"


def create_pending_approval(
    db: Session,
    *,
    user: User,
    proposed_payload: dict[str, Any],
    raw_token: str,
    settings: Settings | None = None,
    request_id: str | None = None,
    trace_id: str | None = None,
    span_id: str | None = None,
) -> PendingApprovalResult:
    """Create a pending approval. Stores only token hash; returns raw token."""
    settings = settings or get_settings()
    now = utc_now()
    expires_at = now + timedelta(minutes=settings.approval_ttl_minutes)
    payload_json = canonical_payload_json(proposed_payload)
    approval = AssistantApproval(
        user_id=user.id,
        token_hash=hash_token(raw_token),
        payload_hash=_sha256_hex(payload_json),
        proposed_payload_json=payload_json,
        status=ApprovalStatus.PENDING.value,
        expires_at=expires_at,
        created_at=now,
    )
    db.add(approval)
    db.flush()
    _audit(
        db,
        actor_id=user.id,
        action="approval_requested",
        outcome=AuditOutcome.SUCCESS,
        target_type="approval",
        target_id=str(approval.id),
        request_id=request_id,
        trace_id=trace_id,
        span_id=span_id,
    )
    db.commit()
    db.refresh(approval)
    return PendingApprovalResult(approval=approval, raw_token=raw_token)


def _get_approval_for_update(db: Session, approval_id: int) -> AssistantApproval | None:
    # SQLite doesn't support FOR UPDATE; single-writer transaction is sufficient.
    return db.scalar(select(AssistantApproval).where(AssistantApproval.id == approval_id))


def _conflict(
    db: Session,
    *,
    approval: AssistantApproval | None,
    actor_id: int | None,
    request_id: str | None,
    trace_id: str | None,
    span_id: str | None,
) -> HTTPException:
    _audit(
        db,
        actor_id=actor_id,
        action="approval_conflict",
        outcome=AuditOutcome.CONFLICT,
        target_type="approval",
        target_id=str(approval.id) if approval is not None else None,
        request_id=request_id,
        trace_id=trace_id,
        span_id=span_id,
    )
    db.commit()
    return _problem(409, "Approval request is invalid, expired, or already used.", "conflict")


def _is_expired(approval: AssistantApproval, now: datetime) -> bool:
    expires_at = approval.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    return expires_at <= now


def confirm_approval(
    db: Session,
    *,
    current_user: User,
    approval_id: int,
    token: str,
    decision: str,
    request_id: str | None = None,
    trace_id: str | None = None,
    span_id: str | None = None,
) -> tuple[str, Ticket | None]:
    """Atomically approve or cancel a pending approval.

    Returns (status, ticket_or_none).
    """
    if decision not in {"approve", "cancel"}:
        raise _problem(422, "decision must be 'approve' or 'cancel'.", "validation_error")

    approval = _get_approval_for_update(db, approval_id)
    if approval is None:
        raise _conflict(
            db,
            approval=None,
            actor_id=current_user.id,
            request_id=request_id,
            trace_id=trace_id,
            span_id=span_id,
        )

    now = utc_now()

    def conflict() -> HTTPException:
        return _conflict(
            db,
            approval=approval,
            actor_id=current_user.id,
            request_id=request_id,
            trace_id=trace_id,
            span_id=span_id,
        )

    # Ownership check (non-disclosing conflict)
    if approval.user_id != current_user.id:
        raise conflict()

    # Status/expiry checks
    if approval.status != ApprovalStatus.PENDING.value or _is_expired(approval, now):
        # Mark expired if pending but past TTL
        if approval.status == ApprovalStatus.PENDING.value and _is_expired(approval, now):
            approval.status = ApprovalStatus.EXPIRED.value
        raise conflict()

    # Token hash check
    if not token or hash_token(token) != approval.token_hash:
        raise conflict()

    # Payload hash integrity check (tamper protection)
    expected_payload_hash = _sha256_hex(approval.proposed_payload_json)
    if expected_payload_hash != approval.payload_hash:
        raise conflict()

    if decision == "cancel":
        approval.status = ApprovalStatus.CANCELLED.value
        approval.used_at = now
        _audit(
            db,
            actor_id=current_user.id,
            action="approval_cancelled",
            outcome=AuditOutcome.SUCCESS,
            target_type="approval",
            target_id=str(approval.id),
            request_id=request_id,
            trace_id=trace_id,
            span_id=span_id,
        )
        db.commit()
        db.refresh(approval)
        return "cancelled", None

    # Approve: atomic pending->used + ticket create in ONE transaction.
    payload = json.loads(approval.proposed_payload_json)
    policy_doc, policy_section = _parse_policy_citation(
        str(payload.get("policy_citation") or "")
    )
    ai_summary = _build_ai_summary(payload, policy_doc, policy_section)
    ticket = Ticket(
        ticket_code=_next_ticket_code(db),
        requester_id=current_user.id,
        title=str(payload.get("title", "")),
        description=str(payload.get("description", "")),
        category=str(payload.get("category", "general")),
        priority=str(payload.get("priority", "medium")),
        status=TicketStatus.PENDING_APPROVAL.value,
        ai_summary=ai_summary,
        policy_doc=policy_doc,
        policy_section=policy_section,
    )
    db.add(ticket)
    db.flush()

    approval.status = ApprovalStatus.USED.value
    approval.used_at = now

    _audit(
        db,
        actor_id=current_user.id,
        action="approval_confirmed",
        outcome=AuditOutcome.SUCCESS,
        target_type="approval",
        target_id=str(approval.id),
        request_id=request_id,
        trace_id=trace_id,
        span_id=span_id,
    )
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
    db.refresh(approval)
    return "created", ticket
