"""Unit tests for security helpers."""

from __future__ import annotations

from app.core.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)


def test_password_hash_and_verify() -> None:
    hashed = hash_password("TestPassword123!")
    assert hashed != "TestPassword123!"
    assert verify_password("TestPassword123!", hashed) is True
    assert verify_password("wrong", hashed) is False


def test_jwt_round_trip() -> None:
    token = create_access_token(subject=42, role="employee", expires_minutes=5)
    payload = decode_access_token(token)
    assert payload["sub"] == "42"
    assert payload["role"] == "employee"
    assert "exp" in payload
