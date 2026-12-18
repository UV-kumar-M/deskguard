"""Chat routes: SSE/JSON assistant responses plus approval confirmation."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import re
from collections.abc import AsyncIterator, Awaitable, Callable

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.ai.agent import AgentResult, run_agent
from app.ai.providers import SAFE_FALLBACK_TEXT
from app.core.config import Settings, get_settings
from app.core.rate_limit import enforce_user_rate_limit
from app.core.rbac import get_current_user
from app.db.models import User
from app.db.session import get_db
from app.observability.logging import set_log_metadata
from app.observability.metrics import daily_metrics
from app.observability.otel import start_span
from app.schemas.chat import ChatApproveRequest, ChatApproveResponse, ChatRequest, ChatResponse
from app.schemas.tickets import TicketDetail
from app.services.approval_service import confirm_approval

_LOGGER = logging.getLogger(__name__)

# Emit word-sized chunks so the UI can paint text progressively without waiting
# for the full answer (offline providers return one completion up front).
_TOKEN_RE = re.compile(r"\S+\s*")

router = APIRouter(prefix="/api/chat", tags=["chat"])


def _to_response(result: AgentResult) -> ChatResponse:
    return ChatResponse(
        answer=result.answer,
        citations=result.citations,
        approval=result.approval,
        status=result.status,
        degraded=result.degraded,
        prompt_version=result.prompt_version,
        provider_used=result.provider_used,
        model_used=result.model_used,
        fallback_used=result.fallback_used,
        latency_ms=result.latency_ms,
        trace_steps=result.trace_steps,
    )


async def _sse_events(
    response_factory: Callable[[], Awaitable[ChatResponse]],
) -> AsyncIterator[str]:
    """Run the agent and emit SSE events progressively (no full buffering before steps/tokens)."""
    queue: asyncio.Queue[tuple[str, str] | None] = asyncio.Queue()

    async def on_step(step: object) -> None:
        data = step.model_dump(mode="json")  # type: ignore[attr-defined]
        await queue.put(("step", json.dumps(data, ensure_ascii=False)))

    async def run() -> None:
        try:
            response = await response_factory(on_step)
        except Exception:
            _LOGGER.error("chat_agent_failed", extra={"event": "chat_agent_failed"})
            response = ChatResponse(
                answer=SAFE_FALLBACK_TEXT,
                status="degraded",
                degraded=True,
            )
        for chunk in _TOKEN_RE.findall(response.answer):
            await queue.put(("token", json.dumps({"text": chunk}, ensure_ascii=False)))
        metadata = json.dumps(response.model_dump(mode="json"), ensure_ascii=False)
        # `metadata` is kept for older clients; `done` is the final event carrying
        # citations and safe trace steps for the collapsible UI dropdown.
        await queue.put(("metadata", metadata))
        await queue.put(("done", metadata))
        await queue.put(None)

    task = asyncio.create_task(run())
    try:
        while True:
            item = await queue.get()
            if item is None:
                break
            event, data = item
            yield f"event: {event}\ndata: {data}\n\n"
    finally:
        if not task.done():
            task.cancel()
        with contextlib.suppress(Exception):
            await task


@router.post("", response_model=ChatResponse)
async def chat_endpoint(
    payload: ChatRequest,
    request: Request,
    db: Session = Depends(get_db),  # noqa: B008
    _: None = Depends(enforce_user_rate_limit),  # noqa: B008
    current_user: User = Depends(get_current_user),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> ChatResponse | StreamingResponse:
    """Answer a chat turn, streaming SSE when requested and JSON otherwise."""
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

    async def run_turn(on_step: Callable[[object], Awaitable[None]] | None = None) -> ChatResponse:
        try:
            with start_span(
                "assistant.generate",
                attributes={
                    "deskguard.request_id": getattr(request.state, "request_id", ""),
                    "deskguard.prompt_version": settings.prompt_version,
                    "deskguard.model_used": "",
                    "deskguard.fallback_used": False,
                },
            ) as span:
                result = await run_agent(
                    payload.message,
                    current_user=current_user,
                    db=db,
                    settings=settings,
                    request_id=getattr(request.state, "request_id", None),
                    trace_id=getattr(request.state, "trace_id", None),
                    span_id=getattr(request.state, "span_id", None),
                    on_step=on_step,
                    history=[h.model_dump() for h in payload.history],
                )
                span.set_attribute("assistant.prompt_version", result.prompt_version)
                span.set_attribute("assistant.provider_used", result.provider_used)
                span.set_attribute("assistant.model_used", result.model_used)
                span.set_attribute("assistant.fallback_used", ",".join(result.fallback_used))
                span.set_attribute("assistant.latency_ms", result.latency_ms)
                span.set_attribute("deskguard.prompt_version", result.prompt_version)
                span.set_attribute("deskguard.model_used", result.model_used)
                span.set_attribute("deskguard.fallback_used", bool(result.fallback_used))
                span.set_attribute("deskguard.latency_ms", result.latency_ms)
        except Exception:
            # Fail closed with a safe response; never echo payload or provider secrets.
            _LOGGER.error("chat_agent_failed", extra={"event": "chat_agent_failed"})
            daily_metrics.record_request(latency_ms=0.0, is_error=True, provider="offline")
            result = AgentResult(
                answer=SAFE_FALLBACK_TEXT,
                status="degraded",
                degraded=True,
                prompt_version=settings.prompt_version,
            )
        request.state.metrics_recorded = True
        response = _to_response(result)
        metadata = {
            "prompt_version": response.prompt_version,
            "model_used": response.model_used,
            "fallback_used": bool(response.fallback_used),
            "latency_ms": response.latency_ms,
        }
        request.state.log_metadata = metadata
        set_log_metadata(**metadata)
        _LOGGER.info(
            "assistant_response",
            extra={
                "event": "assistant_response",
                "status": response.status,
                "prompt_version": response.prompt_version,
                "provider_used": response.provider_used,
                "model_used": response.model_used,
                "fallback_used": bool(response.fallback_used),
                "latency_ms": response.latency_ms,
                "request_id": getattr(request.state, "request_id", ""),
            },
        )
        return response

    wants_stream = payload.stream or "text/event-stream" in request.headers.get(
        "accept", ""
    ).lower()
    if wants_stream:
        # `run_agent` (or fallback handler) records metrics when the stream runs;
        # prevent middleware from double-counting when StreamingResponse returns early.
        request.state.metrics_recorded = True
        return StreamingResponse(
            _sse_events(run_turn),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )
    return await run_turn()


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
