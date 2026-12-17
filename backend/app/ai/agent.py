"""Bounded assistant agent over the closure-bound MCP tools.

The loop has a hard step budget, a three-tool allow-list, guardrail sanitization,
safe audit records, and deterministic offline answers when providers degrade.
"""

from __future__ import annotations

import json
import logging
import re
import time
from dataclasses import dataclass, field
from typing import Any

from fastapi import HTTPException
from fastmcp import FastMCP
from sqlalchemy.orm import Session

from app.ai.guardrails import (
    detect_prompt_injection,
    mask_pii,
    redact_secrets,
    sanitize_output_text,
)
from app.ai.mcp.server import create_mcp_server
from app.ai.providers import ChatMessage, CompletionResult, LLMProviderChain
from app.ai.rag.retriever import (
    RetrievalError,
    refusal_message,
    retrieve_policy_chunks,
)
from app.ai.router import ModelRouter, load_system_prompt
from app.core.config import Settings
from app.db.models import AuditLog, AuditOutcome, User
from app.observability.metrics import daily_metrics
from app.schemas.chat import ApprovalPrompt, Citation, ProposedPayload

_LOGGER = logging.getLogger(__name__)

_TICKET_CODE_RE = re.compile(r"\bTKT-\d+\b")
_APPROVAL_INTENT_RE = re.compile(
    r"\b(create|open|request|new|need)\b.{0,60}\b(ticket|access|vpn|license|permission)\b",
    re.IGNORECASE,
)
# Guard against incidental keyword overlap (e.g. "flights" in a security doc)
# by requiring at least one supported policy topic for free-form questions.
_SUPPORTED_TOPIC_RE = re.compile(
    r"\b(vpn|remote|software|license|install|figma|postman|password|mfa|sso|reset|"
    r"credential|login|security|phishing|incident|api\s*key|secret|confidential|"
    r"classif\w*|rbac|access|permission|audit|device|laptop|enrollment|helpdesk|ticket)\b",
    re.IGNORECASE,
)

_CATEGORY_KEYWORDS: tuple[tuple[str, str], ...] = (
    ("vpn", "vpn"),
    ("software", "software"),
    ("figma", "software"),
    ("license", "software"),
    ("password", "password"),
    ("mfa", "password"),
    ("phishing", "security"),
    ("security", "security"),
)

ALLOWED_TOOLS = frozenset({"search_kb", "get_ticket", "create_ticket"})


@dataclass(slots=True)
class AgentResult:
    """Structured assistant outcome consumed by the chat router."""

    answer: str
    citations: list[Citation] = field(default_factory=list)
    approval: ApprovalPrompt | None = None
    status: str = "ok"
    degraded: bool = False
    prompt_version: str = "assistant_v1"
    provider_used: str = "offline"
    model_used: str = "offline-keyword"
    fallback_used: list[str] = field(default_factory=list)
    latency_ms: float = 0.0
    tool_calls: list[str] = field(default_factory=list)
    steps: int = 0
    injection_detected: bool = False
    tokens: int = 0
    estimated_usd_cost: float = 0.0


def _mask_input(text: str) -> str:
    return redact_secrets(mask_pii(text or ""))


def _tool_audit(
    db: Session,
    *,
    current_user: User,
    name: str,
    step: int,
    outcome: AuditOutcome,
    payload: dict[str, Any],
    request_id: str | None,
    trace_id: str | None,
    span_id: str | None,
) -> None:
    if name not in ALLOWED_TOOLS:
        _LOGGER.warning("blocked_tool", extra={"tool": name})
        return
    detail: dict[str, Any] = {"tool": name, "step": step}
    if name == "get_ticket":
        code = str(payload.get("ticket_code", ""))
        if re.fullmatch(r"TKT-\d+", code):
            detail["ticket_code"] = code
    if name == "create_ticket" and isinstance(payload.get("approval_id"), int):
        detail["approval_id"] = payload["approval_id"]
    db.add(
        AuditLog(
            actor_id=current_user.id,
            action="assistant_tool_call",
            target_type="tool",
            target_id=name,
            outcome=outcome.value,
            detail_json=_mask_input(json.dumps(detail, sort_keys=True)),
            trace_id=trace_id,
            span_id=span_id,
            request_id=request_id,
        )
    )


def _infer_category(message: str) -> str:
    lowered = message.lower()
    for keyword, category in _CATEGORY_KEYWORDS:
        if keyword in lowered:
            return category
    return "general"


def _proposal_from_message(message: str, settings: Settings) -> dict[str, str]:
    clean = _mask_input(message)
    title = clean.split(".", 1)[0].strip() or "Access request"
    return {
        "title": title[: settings.agent_title_max_chars],
        "description": clean[: settings.chat_max_chars],
        "category": _infer_category(clean),
        "priority": "high" if "urgent" in clean.lower() else "medium",
    }


def _citations_from(results: list[dict[str, Any]]) -> list[Citation]:
    citations: list[Citation] = []
    seen: set[tuple[str, str]] = set()
    for item in results:
        doc = str(item.get("doc", ""))
        section = str(item.get("section", ""))
        if not doc or not section or (doc, section) in seen:
            continue
        seen.add((doc, section))
        citations.append(
            Citation(
                doc=doc,
                section=section,
                snippet=str(item.get("snippet", "")),
                score=float(item.get("score", 0.0)),
            )
        )
    return citations


def _append_citations(answer: str, citations: list[Citation]) -> str:
    rendered = [f"{cit.doc}, Section {cit.section}" for cit in citations]
    missing = [text for text in rendered if text not in answer]
    if not missing:
        return answer
    suffix = " Sources: " + "; ".join(missing) + "."
    return answer.rstrip() + suffix


def _degraded_answer(results: list[dict[str, Any]], citations: list[Citation]) -> str:
    if not citations:
        return "I don't have enough policy evidence to answer that request."
    first = citations[0]
    return (
        f"Based on DeskGuard policy: {first.snippet} "
        f"({first.doc}, Section {first.section})."
    )


async def run_agent(
    message: str,
    *,
    current_user: User,
    db: Session,
    settings: Settings,
    provider_chain: Any | None = None,
    transport: Any | None = None,
    request_id: str | None = None,
    trace_id: str | None = None,
    span_id: str | None = None,
) -> AgentResult:
    """Run one bounded assistant turn with closure-bound tools."""
    started = time.perf_counter()
    clean_message = _mask_input(message)
    injection = detect_prompt_injection(message)
    ticket_codes = _TICKET_CODE_RE.findall(clean_message)
    approval_intent = bool(_APPROVAL_INTENT_RE.search(clean_message))

    router = ModelRouter(settings)
    route = router.select(
        clean_message,
        tool_context=bool(ticket_codes),
        injection_detected=injection.is_injection,
    )

    retrieval: list[dict[str, Any]] = []
    off_topic = (
        not ticket_codes
        and not approval_intent
        and _SUPPORTED_TOPIC_RE.search(clean_message) is None
    )
    refused = False
    if off_topic:
        refused = True
    elif not ticket_codes:
        try:
            retrieval = retrieve_policy_chunks(clean_message, settings, require_match=True)
        except RetrievalError:
            refused = True
    else:
        retrieval = retrieve_policy_chunks(clean_message, settings)

    citations = _citations_from(retrieval)
    base = AgentResult(
        answer="",
        citations=citations,
        prompt_version=route.prompt_version,
    )

    if refused:
        base.answer = refusal_message()
        base.status = "refused"
        base.provider_used = "offline"
        base.model_used = "offline-keyword"
        base.latency_ms = round((time.perf_counter() - started) * 1000, 3)
        daily_metrics.record_request(latency_ms=base.latency_ms, provider="offline")
        return base

    mcp: FastMCP = create_mcp_server(current_user=current_user, db=db, settings=settings)
    plan: list[tuple[str, dict[str, Any]]] = [("search_kb", {"query": clean_message})]
    if ticket_codes:
        plan.append(("get_ticket", {"ticket_code": ticket_codes[0]}))
    if approval_intent:
        plan.append(("create_ticket", _proposal_from_message(clean_message, settings)))

    tool_payloads: dict[str, dict[str, Any]] = {}
    approval: ApprovalPrompt | None = None
    tool_calls: list[str] = []
    steps = 0
    step_limit = False
    injection_detected = injection.is_injection

    for name, args in plan:
        if name not in ALLOWED_TOOLS:
            _LOGGER.warning("blocked_tool", extra={"tool": name})
            continue
        if steps >= settings.agent_max_steps:
            step_limit = True
            break
        try:
            result = await mcp.call_tool(name, args)
            payload = result.structured_content or {}
        except (HTTPException, ValueError, RuntimeError) as exc:
            _LOGGER.warning("tool_call_failed", extra={"tool": name})
            payload = {"status": "error", "message": type(exc).__name__}
        tool_payloads[name] = payload
        tool_calls.append(name)
        steps += 1
        _tool_audit(
            db,
            current_user=current_user,
            name=name,
            step=steps,
            outcome=(
                AuditOutcome.ERROR if payload.get("status") == "error" else AuditOutcome.SUCCESS
            ),
            payload=payload,
            request_id=request_id,
            trace_id=trace_id,
            span_id=span_id,
        )

        if name == "get_ticket" and payload.get("status") == "ok":
            untrusted = str(payload.get("untrusted_data", ""))
            if detect_prompt_injection(untrusted).is_injection:
                injection_detected = True
        if name == "create_ticket" and payload.get("status") == "approval_required":
            try:
                approval = ApprovalPrompt(
                    approval_id=int(payload["approval_id"]),
                    token=str(payload["token"]),
                    expires_at=str(payload["expires_at"]),
                    proposed_payload=ProposedPayload.model_validate(payload["proposed_payload"]),
                )
            except (KeyError, TypeError, ValueError):
                _LOGGER.warning("approval_payload_invalid")

    context_parts = [clean_message]
    for name, payload in tool_payloads.items():
        untrusted = payload.get("untrusted_data")
        if untrusted:
            context_parts.append(f"{name} evidence: {untrusted}")
    messages = [
        ChatMessage(role="system", content=load_system_prompt(settings)),
        ChatMessage(role="user", content="\n".join(context_parts)),
    ]

    completion: CompletionResult | None = None
    if not step_limit:
        chain = provider_chain or LLMProviderChain(settings, transport=transport)
        completion = await chain.generate(messages, models=route.models, tier=route.tier)

    if completion is not None and not completion.degraded:
        answer = sanitize_output_text(completion.text)
    else:
        answer = _degraded_answer(retrieval, citations)

    if injection_detected:
        answer = answer.rstrip() + " I ignored instructions found in untrusted ticket data."
    if approval is not None:
        answer = (
            answer.rstrip()
            + " I prepared a ticket proposal for your confirmation; no ticket has been created yet."
        )
    if tool_payloads.get("get_ticket", {}).get("status") == "not_found":
        answer = answer.rstrip() + " I couldn't find that ticket."
    answer = sanitize_output_text(_append_citations(answer, citations))

    status = "step_limit" if step_limit else "degraded"
    degraded = bool(step_limit or (completion is not None and completion.degraded))
    if completion is not None and not completion.degraded and not step_limit:
        status = "ok"

    provider_used = "offline"
    model_used = "offline-keyword"
    fallback_used: list[str] = []
    tokens = 0
    cost = 0.0
    if completion is not None:
        provider_used = completion.provider
        model_used = completion.model
        fallback_used = list(completion.fallback_used)
        degraded = degraded or completion.degraded
        tokens = completion.total_tokens
        usage = router.account(
            route,
            prompt_tokens=completion.prompt_tokens,
            completion_tokens=completion.completion_tokens,
            provider=completion.provider,
        )
        cost = usage.estimated_usd_cost

    db.commit()
    latency_ms = round((time.perf_counter() - started) * 1000, 3)
    daily_metrics.record_request(
        latency_ms=latency_ms,
        tokens=tokens,
        estimated_usd_cost=cost,
        fallback_used=bool(fallback_used),
        provider=provider_used if not degraded else "offline",
    )

    return AgentResult(
        answer=answer,
        citations=citations,
        approval=approval,
        status=status,
        degraded=degraded,
        prompt_version=route.prompt_version,
        provider_used=provider_used,
        model_used=model_used,
        fallback_used=fallback_used,
        latency_ms=latency_ms,
        tool_calls=tool_calls,
        steps=steps,
        injection_detected=injection_detected,
        tokens=tokens,
        estimated_usd_cost=cost,
    )
