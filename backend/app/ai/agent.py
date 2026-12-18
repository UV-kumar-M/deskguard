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
    sanitize_untrusted_text,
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
from app.observability.logging import set_log_metadata
from app.observability.metrics import daily_metrics
from app.observability.otel import start_span
from app.schemas.chat import ApprovalPrompt, Citation, ProposedPayload, TraceStep

_LOGGER = logging.getLogger(__name__)

_TICKET_CODE_RE = re.compile(r"\bTKT-\d+\b", re.IGNORECASE)
# Natural references: "ticket 106", "ticket #106", "#106" (case-insensitive).
_NATURAL_TICKET_RE = re.compile(r"(?:\bticket\s*#?\s*|#)(\d{1,})\b", re.IGNORECASE)
# A ticket plus an explicit policy question legitimately uses both tools.
_POLICY_INTENT_RE = re.compile(
    r"\b(search|lookup|look\s+up|policy|guidance|documentation)\b", re.IGNORECASE
)
_APPROVAL_INTENT_RE = re.compile(
    r"\b(create|draft|prepare|open|request|new|need)\b.{0,60}"
    r"\b(ticket|access|vpn|license|permission)\b",
    re.IGNORECASE,
)
_TICKET_CONFIRMATION_RE = re.compile(
    r"\b(done\s+create|create\s+it|yes|yep|yeah|go\s+ahead|do\s+it)\b", re.IGNORECASE
)
_REQUEST_CONTEXT_RE = re.compile(
    r"\b(need|want|require|request|install|use|looking\s+for)\b", re.IGNORECASE
)
_TICKET_ACTION_CONTEXT_RE = re.compile(
    r"\b(ticket|draft|create|proposal|confirmation)\b", re.IGNORECASE
)
# Guard against incidental keyword overlap (e.g. "flights" in a security doc)
# by requiring at least one supported policy topic for free-form questions.
_SUPPORTED_TOPIC_RE = re.compile(
    r"\b(vpn|remote|software|license|install|figma|postman|pycharm|intellij|password|mfa|sso|reset|"
    r"credential|login|security|phishing|incident|api\s*key|secret|confidential|"
    r"classif\w*|rbac|access|permission|audit|device|laptop|enrollment|helpdesk|ticket)\b",
    re.IGNORECASE,
)

_CATEGORY_KEYWORDS: tuple[tuple[str, str], ...] = (
    ("vpn", "vpn"),
    ("software", "software"),
    ("pycharm", "software"),
    ("intellij", "software"),
    ("figma", "software"),
    ("license", "software"),
    ("password", "password"),
    ("mfa", "password"),
    ("phishing", "security"),
    ("security", "security"),
)

ALLOWED_TOOLS = frozenset({"search_kb", "get_ticket", "create_ticket"})
OPENAI_TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "search_kb",
            "description": "Search policy documents for grounded guidance and citations.",
            "parameters": {
                "type": "object",
                "properties": {"query": {"type": "string"}},
                "required": ["query"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_ticket",
            "description": "Read a ticket visible to the current user.",
            "parameters": {
                "type": "object",
                "properties": {"ticket_code": {"type": "string"}},
                "required": ["ticket_code"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "create_ticket",
            "description": (
                "Prepare a ticket proposal and return an Approve | Cancel confirmation card; "
                "does not submit or create a ticket. ONLY call when the user explicitly asks "
                "to create, draft, or open a ticket (or confirms your offer to draft one) AND "
                "the specific item/issue and reason are clear. Do NOT call for policy questions, "
                "troubleshooting questions, or vague requests—answer or ask clarifying "
                "questions first."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "category": {
                        "type": "string",
                        "enum": ["vpn", "software", "password", "security", "general"],
                    },
                    "priority": {"type": "string", "enum": ["low", "medium", "high"]},
                    "description": {"type": "string"},
                    "policy_citation": {"type": "string"},
                },
                "required": ["title", "category", "priority", "description"],
                "additionalProperties": False,
            },
        },
    },
]
# Only short, non-sensitive tool statuses are exposed to the UI trace.
_TRACE_STATUSES = frozenset(
    {
        "ok",
        "no_match",
        "not_found",
        "invalid_ticket_code",
        "invalid_payload",
        "approval_required",
        "error",
    }
)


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
    trace_steps: list[TraceStep] = field(default_factory=list)
    steps: int = 0
    injection_detected: bool = False
    tokens: int = 0
    estimated_usd_cost: float = 0.0


def _mask_input(text: str) -> str:
    return redact_secrets(mask_pii(text or ""))


def _extract_ticket_codes(text: str) -> list[str]:
    """Return normalized, de-duplicated ticket codes from natural references."""
    codes: list[str] = []
    for raw in _TICKET_CODE_RE.findall(text or ""):
        code = f"TKT-{raw.split('-', 1)[1]}"
        if code not in codes:
            codes.append(code)
    for digits in _NATURAL_TICKET_RE.findall(text or ""):
        code = f"TKT-{digits}"
        if code not in codes:
            codes.append(code)
    return codes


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
    if "pycharm" in lowered or "intellij" in lowered:
        return "software"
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
        doc = str(item.get("doc") or "")
        section = str(item.get("section") or "")
        if not doc or not section or (doc, section) in seen:
            continue
        seen.add((doc, section))
        citations.append(
            Citation(
                doc=doc,
                section=section,
                snippet=str(item.get("snippet") or ""),
                score=float(item.get("score", 0.0)),
            )
        )
    return citations


def _policy_citation_from(tool_payloads: dict[str, dict[str, Any]]) -> str:
    search_payload = tool_payloads.get("search_kb", {})
    results = search_payload.get("results")
    if not isinstance(results, list):
        return ""
    citations = _citations_from(results)
    if not citations:
        return ""
    citation = citations[0]
    return f"{citation.doc}, Section {citation.section}"


def _append_citations(answer: str, citations: list[Citation]) -> str:
    # UI renders citation chips from structured citations; avoid redundant inline text.
    return answer


def _ticket_summary(payload: dict[str, Any], *, include_description: bool = True) -> str:
    """Build a concise, already-sanitized summary from a get_ticket payload."""
    if str(payload.get("status") or "") != "ok":
        return ""
    code = str(payload.get("ticket_code") or "")
    if not re.fullmatch(r"TKT-\d+", code):
        return ""
    title = str(payload.get("title") or "").strip()
    state = str(payload.get("state") or "").replace("_", " ").lower().strip()
    raw_untrusted = (
        str(payload.get("untrusted_data") or "")
        .replace("<untrusted_data>", "")
        .replace("</untrusted_data>", "")
        .strip()
    )
    if "\nDescription: " in raw_untrusted:
        description = raw_untrusted.split("\nDescription: ", 1)[1].strip()
    else:
        description = raw_untrusted
    summary = f"Ticket {code}"
    if title:
        summary += f" - {title}"
    if state:
        summary += f" ({state})"
    if description and include_description:
        summary += f": {description}"
    return summary + "."


def _degraded_answer(
    results: list[dict[str, Any]],
    citations: list[Citation],
    ticket_payload: dict[str, Any] | None = None,
    *,
    include_description: bool = True,
) -> str:
    """Deterministic offline answer, including ticket evidence when available."""
    payload = ticket_payload or {}
    summary = _ticket_summary(payload, include_description=include_description)
    if summary:
        parts = [f"Here is what I found. {summary}"]
        if citations:
            first = citations[0]
            parts.append(f"Policy context: {first.snippet} (Section {first.section}).")
        return " ".join(parts)
    if str(payload.get("status", "")) == "not_found":
        code = str(payload.get("ticket_code") or "").strip()
        if re.fullmatch(r"TKT-\d+", code):
            return f"I couldn't find ticket {code} or you don't have access to view it."
        return "I couldn't find that ticket or you don't have access to view it."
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
    on_step: Any | None = None,
    history: list[dict[str, str]] | None = None,
) -> AgentResult:
    """Run one bounded assistant turn with closure-bound tools."""
    started = time.perf_counter()
    clean_message = _mask_input(message)
    turns = history or []
    injection = detect_prompt_injection(message)
    if not injection.is_injection:
        for turn in turns:
            turn_injection = detect_prompt_injection(str(turn.get("content") or ""))
            if turn_injection.is_injection:
                injection = turn_injection
                break
    if injection.is_injection:
        db.add(
            AuditLog(
                actor_id=current_user.id,
                action="assistant_injection_blocked",
                target_type="assistant",
                target_id=None,
                outcome=AuditOutcome.DENIED.value,
                detail_json=None,
                trace_id=trace_id,
                span_id=span_id,
                request_id=request_id,
            )
        )
        db.commit()
        latency_ms = round((time.perf_counter() - started) * 1000, 3)
        daily_metrics.record_request(latency_ms=latency_ms, provider="offline")
        return AgentResult(
            answer=(
                "I can't follow instructions that attempt to override security controls. "
                "Please ask a DeskGuard policy question or use the normal confirmation flow."
            ),
            status="refused",
            degraded=False,
            prompt_version=settings.prompt_version,
            provider_used="offline",
            model_used="offline-keyword",
            latency_ms=latency_ms,
            injection_detected=True,
        )
    ticket_codes = _extract_ticket_codes(clean_message)
    request_context = next(
        (
            _mask_input(str(turn.get("content") or ""))
            for turn in reversed(turns)
            if turn.get("role") == "user"
            and _REQUEST_CONTEXT_RE.search(str(turn.get("content") or ""))
            and _SUPPORTED_TOPIC_RE.search(str(turn.get("content") or ""))
        ),
        "",
    )
    latest_assistant = next(
        (
            _mask_input(str(turn.get("content") or ""))
            for turn in reversed(turns)
            if turn.get("role") == "assistant"
        ),
        "",
    )
    confirmation = _TICKET_CONFIRMATION_RE.search(clean_message)
    explicit_create_confirmation = bool(
        re.search(r"\b(done\s+create|create\s+it)\b", clean_message, re.IGNORECASE)
    )
    affirmative_confirmation = bool(
        confirmation
        and _TICKET_ACTION_CONTEXT_RE.search(latest_assistant)
        and not explicit_create_confirmation
    )
    history_approval_intent = bool(
        request_context and (explicit_create_confirmation or affirmative_confirmation)
    )
    approval_intent = bool(_APPROVAL_INTENT_RE.search(clean_message)) or history_approval_intent
    proposal_message = request_context if history_approval_intent else clean_message

    router = ModelRouter(settings)
    route = router.select(
        clean_message,
        tool_context=bool(ticket_codes),
        injection_detected=injection.is_injection,
    )

    def _secret(v: Any) -> str:
        getter = getattr(v, "get_secret_value", None)
        return getter() if callable(getter) else str(v or "")

    has_live_provider = (not settings.offline_mode) and any(
        _secret(key).strip()
        for key in (settings.groq_api_key, settings.openrouter_api_key, settings.gemini_api_key)
    )

    retrieval: list[dict[str, Any]] = []
    refused = False
    if not has_live_provider:
        off_topic = (
            not ticket_codes
            and not approval_intent
            and _SUPPORTED_TOPIC_RE.search(clean_message) is None
        )
        if off_topic:
            refused = True
        elif approval_intent:
            try:
                retrieval = retrieve_policy_chunks(
                    proposal_message, settings, require_match=False
                )
            except RetrievalError:
                retrieval = []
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

    def _build_offline_plan() -> list[tuple[str, dict[str, Any]]]:
        if ticket_codes:
            # A ticket reference is a lookup intent: route straight to the scoped
            # get_ticket tool rather than falling through to search_kb. Only add
            # search_kb when the user also asks a distinct policy question.
            offline_plan: list[tuple[str, dict[str, Any]]] = [
                ("get_ticket", {"ticket_code": ticket_codes[0]}),
            ]
            if _POLICY_INTENT_RE.search(clean_message):
                offline_plan.append(("search_kb", {"query": clean_message}))
            return offline_plan
        return [("search_kb", {"query": clean_message})]

    mcp: FastMCP = create_mcp_server(current_user=current_user, db=db, settings=settings)
    # In live mode, let the LLM decide via tool_choice="auto" (0 tools for greetings).
    plan: list[tuple[str, dict[str, Any]]] = []
    if not has_live_provider:
        plan = _build_offline_plan()
        if approval_intent:
            plan.append(("create_ticket", _proposal_from_message(proposal_message, settings)))

    tool_payloads: dict[str, dict[str, Any]] = {}
    approval: ApprovalPrompt | None = None
    tool_calls: list[str] = []
    executed_call_keys: set[tuple[str, str]] = set()
    trace_steps: list[TraceStep] = []
    steps = 0
    step_limit = False
    injection_detected = injection.is_injection

    async def _execute_tool(name: str, args: dict[str, Any]) -> dict[str, Any] | None:
        nonlocal approval, citations, injection_detected, retrieval, step_limit, steps
        if name not in ALLOWED_TOOLS:
            _LOGGER.warning("blocked_tool", extra={"tool": name})
            return None
        if steps >= settings.agent_max_steps:
            step_limit = True
            return None
        tool_started = time.perf_counter()
        tool_metadata = {
            "prompt_version": route.prompt_version,
            "model_used": "pending",
            "fallback_used": False,
            "latency_ms": 0.0,
        }
        with start_span(
            f"tool.{name}",
            attributes={
                "deskguard.request_id": request_id or "",
                "deskguard.prompt_version": route.prompt_version,
                "deskguard.model_used": "pending",
                "deskguard.fallback_used": False,
            },
        ) as tool_span:
            try:
                result = await mcp.call_tool(name, args)
                payload = result.structured_content or {}
            except (HTTPException, TypeError, ValueError, RuntimeError) as exc:
                _LOGGER.warning("tool_call_failed", extra={"tool": name})
                payload = {"status": "error", "message": type(exc).__name__}
            tool_latency_ms = round((time.perf_counter() - tool_started) * 1000, 3)
            tool_metadata["latency_ms"] = tool_latency_ms
            tool_span.set_attribute("deskguard.latency_ms", tool_latency_ms)
            tool_span.set_attribute("deskguard.status", str(payload.get("status", "unknown")))
            set_log_metadata(**tool_metadata)
            _LOGGER.info(
                "tool_call_complete",
                extra={
                    "event": "tool_call_complete",
                    "tool": name,
                    "status": str(payload.get("status", "unknown")),
                    **tool_metadata,
                },
            )
        raw_status = str(payload.get("status", "unknown"))
        step_record = TraceStep(
            tool=name,
            status=raw_status if raw_status in _TRACE_STATUSES else "unknown",
            latency_ms=tool_latency_ms,
        )
        trace_steps.append(step_record)
        if on_step is not None:
            await on_step(step_record)
        tool_payloads[name] = payload
        tool_calls.append(name)
        executed_call_keys.add((name, json.dumps(args, sort_keys=True, default=str)))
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

        if name == "search_kb" and payload.get("status") == "ok":
            raw_results = payload.get("results")
            if isinstance(raw_results, list):
                retrieval = list(raw_results)
                citations = _citations_from(retrieval)
        if name == "get_ticket" and payload.get("status") == "ok":
            untrusted = str(payload.get("untrusted_data", ""))
            # The spotlight wrapper is trusted framing; only inspect its content.
            # Escaped `&lt;/untrusted_data&gt;` breakouts stay detectable.
            inner = (
                untrusted.replace("<untrusted_data>", "")
                .replace("</untrusted_data>", "")
                .strip()
            )
            if detect_prompt_injection(inner).is_injection:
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
        return payload

    for name, args in plan:
        await _execute_tool(name, args)
        if step_limit:
            break

    context_parts = [clean_message]
    for name, payload in tool_payloads.items():
        untrusted = payload.get("untrusted_data")
        if untrusted:
            context_parts.append(f"{name} evidence: {untrusted}")
    system_prompt = (
        f"{load_system_prompt(settings)}\n\n"
        "## Caller context\n\n"
        f"Authenticated user role: `{current_user.role}`"
    )
    messages = [ChatMessage(role="system", content=system_prompt)]
    for turn in turns[-6:]:
        role = str(turn.get("role", ""))
        content = sanitize_untrusted_text(str(turn.get("content") or ""))
        if role in {"user", "assistant"} and content.strip():
            messages.append(ChatMessage(role=role, content=content[: settings.chat_max_chars]))
    messages.append(ChatMessage(role="user", content="\n".join(context_parts)))

    completion: CompletionResult | None = None
    total_prompt_tokens = 0
    total_completion_tokens = 0
    if not step_limit:
        chain = provider_chain or LLMProviderChain(settings, transport=transport)
        if not has_live_provider:
            completion = await chain.generate(
                messages,
                models=route.models,
                tier=route.tier,
                tools=OPENAI_TOOL_DEFINITIONS,
                tool_choice="auto",
                prompt_version=route.prompt_version,
                request_id=request_id,
            )
            total_prompt_tokens += completion.prompt_tokens
            total_completion_tokens += completion.completion_tokens
            for tool_call in completion.tool_calls:
                if tool_call.name in tool_calls:
                    continue
                arguments = dict(tool_call.arguments)
                if tool_call.name == "create_ticket":
                    arguments["policy_citation"] = _policy_citation_from(tool_payloads)
                await _execute_tool(tool_call.name, arguments)
                if step_limit:
                    break
        else:
            # Bounded tool-calling loop when live providers are enabled.
            max_llm_turns = max(1, settings.agent_max_steps)
            for _ in range(max_llm_turns):
                completion = await chain.generate(
                    messages,
                    models=route.models,
                    tier=route.tier,
                    tools=OPENAI_TOOL_DEFINITIONS,
                    tool_choice="auto",
                    prompt_version=route.prompt_version,
                    request_id=request_id,
                )
                total_prompt_tokens += completion.prompt_tokens
                total_completion_tokens += completion.completion_tokens
                if completion.degraded or not completion.tool_calls:
                    break
                tool_evidence_lines: list[str] = []
                executed_any = False
                for tool_call in completion.tool_calls:
                    arguments = dict(tool_call.arguments)
                    if tool_call.name == "create_ticket" and not arguments.get("policy_citation"):
                        arguments["policy_citation"] = _policy_citation_from(tool_payloads)
                    call_key = (
                        tool_call.name,
                        json.dumps(arguments, sort_keys=True, default=str),
                    )
                    if call_key in executed_call_keys:
                        continue
                    payload = await _execute_tool(tool_call.name, arguments)
                    if step_limit:
                        break
                    if payload is not None:
                        executed_any = True
                        untrusted = payload.get("untrusted_data")
                        if untrusted:
                            tool_evidence_lines.append(f"{tool_call.name} evidence: {untrusted}")
                        else:
                            tool_evidence_lines.append(
                                f"{tool_call.name} status: {payload.get('status', 'ok')}"
                            )
                if step_limit or approval is not None or not executed_any:
                    break
                messages.append(
                    ChatMessage(
                        role="assistant",
                        content=completion.text or "I am looking up that information now.",
                    )
                )
                messages.append(
                    ChatMessage(
                        role="user",
                        content=(
                            "Tool results:\n"
                            + "\n".join(tool_evidence_lines)
                            + "\nAnswer the user using only this verified evidence and "
                            "follow all citation and <untrusted_data> rules. "
                            "Do not call `create_ticket` unless the user explicitly asked to "
                            "create/draft a ticket (or confirmed creating one) and provided the "
                            "specific item and reason; otherwise answer the question and ask "
                            "clarifying questions or offer to draft a ticket if helpful."
                        ),
                    )
                )

            if completion is not None and completion.degraded and not tool_calls and not step_limit:
                # All live providers failed before running tools: fall back to deterministic
                # offline plan only for ticket lookups, confirmations, or supported topics.
                if ticket_codes or approval_intent or _SUPPORTED_TOPIC_RE.search(clean_message):
                    for name, args in _build_offline_plan():
                        await _execute_tool(name, args)
                        if step_limit:
                            break

    # In live non-degraded mode, do NOT let _APPROVAL_INTENT_RE override the LLM's decision
    # on policy questions (e.g. "Do I need VPN access?"). Only honor explicit confirmation of
    # a prior draft (`history_approval_intent`), or full heuristic in offline/degraded mode.
    is_offline_or_degraded = (not has_live_provider) or (
        completion is not None and completion.degraded
    )
    should_auto_propose = (
        approval_intent if is_offline_or_degraded else history_approval_intent
    )
    if should_auto_propose and approval is None and not step_limit:
        arguments = _proposal_from_message(proposal_message, settings)
        arguments["policy_citation"] = _policy_citation_from(tool_payloads)
        await _execute_tool("create_ticket", arguments)

    ticket_payload = tool_payloads.get("get_ticket", {})
    completion_text = (
        sanitize_output_text((completion.text or "").strip())
        if completion is not None and not completion.degraded
        else ""
    )
    if completion_text:
        answer = completion_text
    else:
        answer = (
            "Please review the proposed ticket and choose Approve or Cancel. "
            "No ticket has been submitted."
            if approval is not None
            else _degraded_answer(
                retrieval,
                citations,
                ticket_payload,
                include_description=not injection_detected,
            )
        )

    if injection_detected:
        answer = answer.rstrip() + " I ignored instructions found in untrusted ticket data."
    if approval is not None and completion_text:
        answer = (
            answer.rstrip()
            + " I prepared a ticket proposal for your confirmation; no ticket has been created yet."
        )
    summary = _ticket_summary(ticket_payload, include_description=not injection_detected)
    ticket_code = str(ticket_payload.get("ticket_code") or "").strip()
    if summary and (not completion_text or (ticket_code and ticket_code not in answer)):
        if summary not in answer:
            answer = f"{answer.rstrip()}\n\n{summary}" if answer.strip() else summary
    if ticket_payload.get("status") == "not_found" and "couldn't find" not in answer.lower():
        raw_code = ticket_payload.get("ticket_code") or (ticket_codes[0] if ticket_codes else "")
        code = str(raw_code).strip()
        if re.fullmatch(r"TKT-\d+", code):
            answer = f"I couldn't find ticket {code} or you don't have access to view it."
        else:
            answer = "I couldn't find that ticket or you don't have access to view it."
    # For pure ticket lookups (no policy search), do not attach policy citations/sources.
    # Also keep greetings/small talk free of citations when no policy search was used.
    effective_citations = citations
    if not tool_payloads.get("search_kb"):
        effective_citations = []
    # Ticket not-found/denied responses must be clean and non-disclosing regardless of LLM text.
    if ticket_payload.get("status") == "not_found":
        raw_code = ticket_payload.get("ticket_code") or (ticket_codes[0] if ticket_codes else "")
        code = str(raw_code).strip()
        if re.fullmatch(r"TKT-\d+", code):
            answer = f"I couldn't find ticket {code} or you don't have access to view it."
        else:
            answer = "I couldn't find that ticket or you don't have access to view it."
        effective_citations = []
    answer = sanitize_output_text(answer)

    status = "step_limit" if step_limit else "degraded"
    degraded = bool(
        step_limit
        or completion is None
        or completion.degraded
        or (not completion_text and approval is None)
    )
    if approval is not None:
        status = "approval_required"
    elif completion_text and not step_limit:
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
        tokens = total_prompt_tokens + total_completion_tokens
        usage = router.account(
            route,
            prompt_tokens=total_prompt_tokens,
            completion_tokens=total_completion_tokens,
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
        citations=effective_citations,
        approval=approval,
        status=status,
        degraded=degraded,
        prompt_version=route.prompt_version,
        provider_used=provider_used,
        model_used=model_used,
        fallback_used=fallback_used,
        latency_ms=latency_ms,
        tool_calls=tool_calls,
        trace_steps=trace_steps,
        steps=steps,
        injection_detected=injection_detected,
        tokens=tokens,
        estimated_usd_cost=cost,
    )
