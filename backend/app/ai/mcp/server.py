"""Per-request FastMCP server with exactly three closure-bound tools.

The caller's identity and DB session are captured in the server factory. Tool
schemas contain no identity/session arguments, so an LLM cannot supply them.
"""

from __future__ import annotations

import secrets
from typing import Any

from fastapi import HTTPException
from fastmcp import FastMCP
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.ai.guardrails import (
    sanitize_untrusted_text,
    spotlight_untrusted_text,
    validate_ticket_id,
)
from app.ai.rag.ingest import load_policy_chunks
from app.ai.rag.retriever import format_citation, retrieve_policy_chunks
from app.core.config import Settings
from app.db.models import Ticket, User
from app.schemas.tickets import TicketCreateRequest
from app.services.approval_service import create_pending_approval
from app.services.ticket_service import get_ticket_scoped


def _requester_display_name(ticket: Ticket) -> str:
    """Return non-PII requester display name without exposing raw email/domain."""
    requester = getattr(ticket, "requester", None)
    if requester is None:
        return "Unknown requester"
    display_name = str(getattr(requester, "display_name", "") or "").strip()
    if display_name:
        return sanitize_untrusted_text(display_name)
    email = str(getattr(requester, "email", "") or "").strip()
    if "@" in email:
        local = email.split("@", 1)[0].replace(".", " ").replace("_", " ").strip()
        if local:
            return sanitize_untrusted_text(local.title())
    return "Unknown requester"


def create_mcp_server(current_user: User, db: Session, settings: Settings) -> FastMCP:
    """Build an MCP server bound to ``current_user`` and ``db`` in closures."""
    mcp = FastMCP("deskguard-assistant")

    @mcp.tool(name="search_kb", description="Search policy docs; returns grounded citations.")
    def search_kb(query: str) -> dict[str, Any]:
        """Retrieve policy sections using the caller-bound settings."""
        try:
            results = retrieve_policy_chunks(query, settings)
        except Exception:
            results = []

        # Pass full section text to the LLM in untrusted_data (up to rag_chunk_max_chars)
        # while keeping structured citation snippets concise for UI badges.
        chunks_by_key: dict[tuple[str, str], list[str]] = {}
        for chunk in load_policy_chunks(settings):
            chunks_by_key.setdefault((chunk.doc, chunk.section), []).append(chunk.text)
        lines = []
        for item in results:
            doc = str(item.get("doc", ""))
            section = str(item.get("section", ""))
            full_text = "\n\n".join(chunks_by_key.get((doc, section), []))
            evidence = full_text or str(item.get("snippet", ""))
            lines.append(f"{format_citation(doc, section)}: {evidence}")
        citations = [
            format_citation(str(item.get("doc", "")), str(item.get("section", "")))
            for item in results
        ]
        return {
            "status": "ok" if results else "no_match",
            "results": results,
            "citations": citations,
            "untrusted_data": spotlight_untrusted_text("\n".join(lines)),
        }

    @mcp.tool(name="get_ticket", description="Read a role-scoped ticket by TKT code.")
    def get_ticket(ticket_code: str) -> dict[str, Any]:
        """Read a ticket visible to the bound user; never disclose cross-user data."""
        try:
            code = validate_ticket_id(ticket_code)
        except ValueError:
            return {"status": "invalid_ticket_code", "message": "Invalid ticket code format."}

        try:
            ticket = get_ticket_scoped(db, current_user=current_user, ticket_code=code)
        except HTTPException as exc:
            if exc.status_code == 404:
                return {"status": "not_found", "message": "Ticket not found."}
            return {"status": "error", "message": "Ticket lookup failed."}

        requester_name = _requester_display_name(ticket)
        ticket_evidence = (
            f"Ticket: {ticket.ticket_code}\n"
            f"Title: {ticket.title}\n"
            f"Requester: {requester_name}\n"
            f"Category: {ticket.category}\n"
            f"Priority: {ticket.priority}\n"
            f"Status: {ticket.status}\n"
            f"Description: {ticket.description}"
        )
        return {
            "status": "ok",
            "ticket_code": ticket.ticket_code,
            "title": sanitize_untrusted_text(ticket.title),
            "requester_name": requester_name,
            "category": ticket.category,
            "priority": ticket.priority,
            "state": ticket.status,
            "untrusted_data": spotlight_untrusted_text(ticket_evidence),
        }

    @mcp.tool(name="create_ticket", description="Propose a ticket; requires user confirmation.")
    def create_ticket(
        title: str,
        description: str,
        category: str,
        priority: str,
        policy_citation: str = "",
    ) -> dict[str, Any]:
        """Create a pending approval only; never write a ticket directly."""
        citation = policy_citation.strip()
        if citation and len(citation) > 300:
            return {"status": "invalid_payload", "message": "Invalid ticket proposal."}
        try:
            proposal = TicketCreateRequest(
                title=title,
                description=description,
                category=category,
                priority=priority,
            )
        except ValidationError:
            return {"status": "invalid_payload", "message": "Invalid ticket proposal."}

        raw_token = secrets.token_urlsafe(settings.approval_token_bytes)
        pending = create_pending_approval(
            db,
            user=current_user,
            proposed_payload={
                **proposal.model_dump(mode="json"),
                **({"policy_citation": citation} if citation else {}),
            },
            raw_token=raw_token,
            settings=settings,
        )
        proposed_payload = proposal.model_dump(mode="json")
        if citation:
            proposed_payload["policy_citation"] = citation
        return {
            "status": "approval_required",
            "approval_id": pending.approval.id,
            "token": raw_token,
            "expires_at": pending.approval.expires_at.isoformat(),
            "proposed_payload": proposed_payload,
        }

    return mcp
