"""Strict auth DTOs."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.db.models import UserRole


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=False)

    email: EmailStr
    password: str = Field(min_length=1, max_length=256)


class UserPublic(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True)

    id: int
    email: EmailStr
    display_name: str
    role: UserRole


class LoginResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    access_token: str
    token_type: str = "bearer"  # noqa: S105 - OAuth2 token type literal, not a secret
    user: UserPublic
