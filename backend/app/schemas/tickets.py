"""Strict ticket DTOs."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints, field_validator

from app.db.models import TicketCategory, TicketPriority, TicketStatus

TicketCode = Annotated[str, StringConstraints(pattern=r"^TKT-\d+$", min_length=5, max_length=20)]


class TicketCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    description: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)
    ]
    category: TicketCategory
    priority: TicketPriority = TicketPriority.MEDIUM


class TicketDecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["APPROVED", "REJECTED"]
    resolution_note: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)
    ]


class TicketSummary(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True)

    id: int
    ticket_code: TicketCode
    requester_id: int
    title: str
    category: TicketCategory
    priority: TicketPriority
    status: TicketStatus
    created_at: datetime
    updated_at: datetime


class TicketDetail(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True)

    id: int
    ticket_code: TicketCode
    requester_id: int
    requester_email: str | None = None
    title: str
    description: str
    category: TicketCategory
    priority: TicketPriority
    status: TicketStatus
    ai_summary: str | None = None
    policy_doc: str | None = None
    policy_section: str | None = None
    resolution_note: str | None = None
    decided_by_id: int | None = None
    decided_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class TicketListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[TicketDetail]
    total: int


class TicketListQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: str = "ALL"
    q: str | None = None

    @field_validator("status")
    @classmethod
    def validate_status(cls, value: str) -> str:
        allowed = {"ALL", *[s.value for s in TicketStatus]}
        if value not in allowed:
            raise ValueError(f"Invalid status filter. Allowed: {sorted(allowed)}")
        return value

    @field_validator("q")
    @classmethod
    def normalize_q(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None
