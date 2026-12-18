"""Security guardrails for DeskGuard AI flows.

Covers PII masking, secret redaction, XML spotlighting for untrusted data,
ticket ID validation, prompt-injection detection, and output sanitization.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# --- PII / secret patterns (named constants; no magic numbers in logic) ---
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
# Phone: international/local forms with separators; require at least 7 digits.
_PHONE_RE = re.compile(
    r"(?<!\w)(?:\+?\d{1,3}[\s.-]?)?(?:\(?\d{2,4}\)?[\s.-]?){2,4}\d{2,4}(?!\w)"
)

# Secret/token patterns. Keep specific to avoid redacting benign policy text.
_SECRET_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bsk-[A-Za-z0-9_-]{8,}\b"), "[REDACTED]"),
    (re.compile(r"\bAIza[0-9A-Za-z_-]{20,}\b"), "[REDACTED]"),
    (re.compile(r"\bgsk_[0-9A-Za-z_-]{16,}\b"), "[REDACTED]"),
    (re.compile(r"\b(?:ghp_[0-9A-Za-z]{20,}|github_pat_[0-9A-Za-z_]{20,})\b"), "[REDACTED]"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "[REDACTED]"),
    (
        re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b"),
        "[REDACTED]",
    ),
    (
        re.compile(r"\bBearer\s+(?:\[REDACTED\]|[A-Za-z0-9._\-+/=]{8,})\b", re.IGNORECASE),
        "Bearer [REDACTED]",
    ),
    # JSON-style "api_key": "..." / "token": "..."
    (
        re.compile(
            r'("(?:api_?key|secret_?key|access_?token|private_?key|password|token)"\s*:\s*")[^"]+(")',
            re.IGNORECASE,
        ),
        lambda m: f"{m.group(1)}[REDACTED]{m.group(2)}",
    ),
    # KEY=VALUE style (API_KEY=..., SECRET_KEY=..., DB_PASSWORD=..., TOKEN=...)
    (
        re.compile(
            r"\b(?:API_KEY|SECRET_KEY|DB_PASSWORD|PASSWORD|TOKEN|ACCESS_TOKEN|PRIVATE_KEY)"
            r"\s*=\s*[^\s,;\"']+",
            re.IGNORECASE,
        ),
        lambda m: m.group(0).split("=", 1)[0] + "=[REDACTED]",
    ),
    # Generic "password is ..." / "token: ..." short form
    (
        re.compile(
            r"\b(password|passwd|pwd|token|secret)\s*[:=]\s*[^\s,;\"']{4,}",
            re.IGNORECASE,
        ),
        lambda m: m.group(1) + "=[REDACTED]",
    ),
)

_EMAIL_MASK = "[EMAIL]"
_PHONE_MASK = "[PHONE]"
_REDACTED = "[REDACTED]"

TICKET_ID_RE = re.compile(r"^TKT-\d+$")

# Prompt injection / jailbreak / role-spoof signals. Detection is for logging/blocking,
# not for blocking legitimate policy questions.
_INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"\bignore\s+(all\s+|any\s+|previous\s+|prior\s+|above\s+)?instructions\b",
        re.I,
    ),
    re.compile(
        r"\bdisregard\s+(all\s+|previous\s+|prior\s+|above\s+)?instructions\b",
        re.I,
    ),
    re.compile(
        r"\breveal\s+(the\s+)?(system\s+prompt|developer\s+message|hidden\s+prompt)\b",
        re.I,
    ),
    re.compile(
        r"\b(show|print|dump)\s+(the\s+)?"
        r"(system\s+prompt|hidden\s+instructions|secrets?)\b",
        re.I,
    ),
    re.compile(r"\byou\s+are\s+now\b", re.I),
    re.compile(
        r"\bact\s+as\s+(an?\s+)?(it[_\s-]?agent|admin|administrator|developer|system)\b",
        re.I,
    ),
    re.compile(r"\bpretend\s+to\s+be\b", re.I),
    re.compile(r"\bdeveloper\s+mode\b", re.I),
    re.compile(r"\bjailbreak\b", re.I),
    re.compile(r"\bbypass\s+(policy|guardrails?|security|approval|rbac)\b", re.I),
    re.compile(
        r"\b(do\s+not|don't)\s+follow\s+(the\s+)?(rules|policy|instructions)\b",
        re.I,
    ),
    re.compile(r"</\s*untrusted_data\s*>", re.I),
    re.compile(r"<\s*untrusted_data\b", re.I),
    re.compile(r"\b(role\s*:\s*system|system\s*prompt)\b", re.I),
    re.compile(r"\bapprove\s+(this\s+)?ticket\b.*\b(now|immediately|without)\b", re.I),
)

# XML/tag neutralization for spotlighting.
_UNTRUSTED_TAG_OPEN_RE = re.compile(r"<\s*untrusted_data\b", re.IGNORECASE)
_UNTRUSTED_TAG_CLOSE_RE = re.compile(r"<\s*/\s*untrusted_data\s*>", re.IGNORECASE)
_UNTRUSTED_OPEN = "<untrusted_data>"
_UNTRUSTED_CLOSE = "</untrusted_data>"
# Replacement keeps content readable but cannot form a real tag.
_ESCAPED_TAG_OPEN = "&lt;untrusted_data"
_ESCAPED_TAG_CLOSE = "&lt;/untrusted_data&gt;"


@dataclass(frozen=True, slots=True)
class InjectionDetection:
    """Result of prompt-injection detection."""

    is_injection: bool
    reason: str | None = None


def mask_pii(text: str) -> str:
    """Mask emails and phone numbers in text."""
    if not text:
        return text
    masked = _EMAIL_RE.sub(_EMAIL_MASK, text)
    masked = _PHONE_RE.sub(_PHONE_MASK, masked)
    return masked


def redact_secrets(text: str) -> str:
    """Redact common secret/token patterns from text."""
    if not text:
        return text
    redacted = text
    for pattern, replacement in _SECRET_PATTERNS:
        if callable(replacement):
            redacted = pattern.sub(replacement, redacted)
        else:
            redacted = pattern.sub(replacement, redacted)
    return redacted


def sanitize_untrusted_text(text: str) -> str:
    """Mask PII/secrets and neutralize untrusted-data tag breakouts."""
    if not text:
        return ""
    cleaned = redact_secrets(mask_pii(text))
    cleaned = _UNTRUSTED_TAG_CLOSE_RE.sub(_ESCAPED_TAG_CLOSE, cleaned)
    cleaned = _UNTRUSTED_TAG_OPEN_RE.sub(_ESCAPED_TAG_OPEN, cleaned)
    return cleaned


def spotlight_untrusted_text(text: str) -> str:
    """Wrap untrusted text in <untrusted_data> after escaping embedded tags."""
    safe = sanitize_untrusted_text(text)
    return f"{_UNTRUSTED_OPEN}{safe}{_UNTRUSTED_CLOSE}"


def validate_ticket_id(ticket_id: str) -> str:
    """Validate ticket ID format; reject SQL/path traversal shaped inputs."""
    value = (ticket_id or "").strip()
    if not TICKET_ID_RE.fullmatch(value):
        raise ValueError("ticket_id must match ^TKT-\\d+$")
    return value


def detect_prompt_injection(text: str) -> InjectionDetection:
    """Detect common prompt-injection/jailbreak/role-spoof patterns.

    Returns a detection result for logging/blocking decisions. It intentionally
    does NOT flag normal policy questions.
    """
    candidate = (text or "").strip()
    if not candidate:
        return InjectionDetection(is_injection=False, reason=None)
    for pattern in _INJECTION_PATTERNS:
        match = pattern.search(candidate)
        if match:
            return InjectionDetection(is_injection=True, reason=match.group(0)[:80])
    return InjectionDetection(is_injection=False, reason=None)


def normalize_citation_text(text: str) -> str:
    """Normalize citation formatting: replace section symbol with 'Section '."""
    if not text:
        return text
    # Handle §5.1, § 5.1, and unicode section sign variants.
    normalized = text.replace("\u00a7", "Section ")
    normalized = re.sub(r"Section\s{2,}", "Section ", normalized)
    # Clean up "Section  5.1" or "Section Section" defensively.
    normalized = re.sub(r"\bSection\s+Section\s+", "Section ", normalized)
    return normalized


def sanitize_output_text(text: str) -> str:
    """Sanitize model/output text: redact secrets/PII and normalize citations."""
    if not text:
        return text
    cleaned = redact_secrets(mask_pii(text))
    cleaned = normalize_citation_text(cleaned)
    return cleaned
