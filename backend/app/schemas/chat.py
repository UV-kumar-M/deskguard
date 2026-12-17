"""Strict chat/approval DTOs."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from app.db.models import TicketCategory, TicketPriority
from app.schemas.tickets import TicketDetail

NonEmptyStr = StringConstraints(strip_whitespace=True, min_length=1)


class ChatHistoryTurn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=2000)


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = Field(min_length=1)
    stream: bool = False
    non_streaming_fallback: bool = True
    history: list[ChatHistoryTurn] = Field(default_factory=list, max_length=10)

    @field_validator("message")
    @classmethod
    def validate_message(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Message must not be empty.")
        return stripped


class Citation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    doc: str
    section: str
    snippet: str
    score: float


class TraceStep(BaseModel):
    """Safe, non-sensitive record of one assistant tool invocation."""

    model_config = ConfigDict(extra="forbid")

    tool: str
    status: str
    latency_ms: float = 0.0


class ProposedPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str
    description: str
    category: TicketCategory
    priority: TicketPriority
    policy_citation: str | None = Field(default=None, max_length=300)


class ApprovalPrompt(BaseModel):
    model_config = ConfigDict(extra="forbid")

    approval_id: int
    token: str
    expires_at: str
    proposed_payload: ProposedPayload


class ChatResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    answer: str
    citations: list[Citation] = Field(default_factory=list)
    approval: ApprovalPrompt | None = None
    status: str = "ok"
    degraded: bool = False
    prompt_version: str = "assistant_v1"
    provider_used: str = "offline"
    model_used: str = "offline-keyword"
    fallback_used: list[str] = Field(default_factory=list)
    latency_ms: float = 0.0
    trace_steps: list[TraceStep] = Field(default_factory=list)


class ChatApproveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    approval_id: int = Field(gt=0)
    token: str = Field(min_length=1)
    decision: Literal["approve", "cancel"]


class ChatApproveResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["created", "cancelled"]
    ticket: TicketDetail | None = None
