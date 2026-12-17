"""Chat routes (REST shell; AI agent wired in Phase 2)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.rate_limit import enforce_user_rate_limit
from app.core.rbac import get_current_user
from app.db.models import User
from app.db.session import get_db
from app.schemas.chat import ChatApproveRequest, ChatApproveResponse, ChatRequest, ChatResponse
from app.schemas.tickets import TicketDetail
from app.services.approval_service import confirm_approval

router = APIRouter(prefix="/api/chat", tags=["chat"])


@router.post("", response_model=ChatResponse)
def chat_endpoint(
    payload: ChatRequest,
    request: Request,
    _: None = Depends(enforce_user_rate_limit),  # noqa: B008
    _current_user: User = Depends(get_current_user),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> ChatResponse:
    _ = request
    # Enforce max length explicitly (validator also strips) so behavior is clear.
    if len(payload.message) > settings.chat_max_chars:
        raise HTTPException(
            status_code=422,
            detail={
                "detail": f"Message must be <= {settings.chat_max_chars} characters.",
                "code": "validation_error",
                "errors": [
                    {
                        "field": "body.message",
                        "message": f"Must be <= {settings.chat_max_chars} characters.",
                        "type": "value_error.max_length",
                    }
                ],
            },
        )

    # Phase 2 wires the real agent/RAG/MCP. This shell enforces auth/rate limit/validation.
    return ChatResponse(
        answer="Chat assistant is not configured in this phase. Please use manual ticket creation.",
        citations=[],
        approval=None,
        status="degraded",
        degraded=True,
        prompt_version=settings.prompt_version,
        model_used="offline-unavailable",
        fallback_used=[],
        latency_ms=0.0,
    )


@router.post("/approve", response_model=ChatApproveResponse)
def chat_approve_endpoint(
    payload: ChatApproveRequest,
    request: Request,
    _: None = Depends(enforce_user_rate_limit),  # noqa: B008
    current_user: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> ChatApproveResponse:
    status, ticket = confirm_approval(
        db,
        current_user=current_user,
        approval_id=payload.approval_id,
        token=payload.token,
        decision=payload.decision,
        request_id=getattr(request.state, "request_id", None),
        trace_id=getattr(request.state, "trace_id", None),
        span_id=getattr(request.state, "span_id", None),
    )
    return ChatApproveResponse(
        status="created" if status == "created" else "cancelled",
        ticket=TicketDetail.model_validate(ticket) if ticket is not None else None,
    )
