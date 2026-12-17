"""Deterministic model routing, prompt loading, and token/cost accounting."""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Literal

from app.core.config import Settings

_PROMPT_VERSION_RE = re.compile(r"^[A-Za-z0-9_-]+$")
_TOKENS_PER_MILLION = 1_000_000

TIER_CHEAP = "cheap"
TIER_STRONG = "strong"


@dataclass(frozen=True, slots=True)
class RouteDecision:
    """Resolved tier, per-provider models, and prompt version for one request."""

    tier: Literal["cheap", "strong"]
    models: dict[str, str]
    prompt_version: str


@dataclass(frozen=True, slots=True)
class TokenUsage:
    """Token counts and estimated USD cost for one completion."""

    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    estimated_usd_cost: float


class ModelRouter:
    """Cheap-by-default routing with deterministic escalation to strong models."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def select(
        self,
        message: str,
        *,
        tool_context: bool = False,
        injection_detected: bool = False,
    ) -> RouteDecision:
        """Pick a tier without calling any provider or LLM."""
        strong = (
            tool_context
            or injection_detected
            or len(message.strip()) >= self.settings.router_strong_message_chars
        )
        tier: Literal["cheap", "strong"] = TIER_STRONG if strong else TIER_CHEAP
        return RouteDecision(
            tier=tier,
            models={
                "groq": (
                    self.settings.groq_model_strong
                    if tier == TIER_STRONG
                    else self.settings.groq_model_fast
                ),
                "openrouter": self.settings.openrouter_model,
                "gemini": self.settings.gemini_model,
            },
            prompt_version=self.settings.prompt_version,
        )

    def account(
        self,
        decision: RouteDecision,
        *,
        prompt_tokens: int,
        completion_tokens: int,
        provider: str,
    ) -> TokenUsage:
        """Convert token counts into an estimated USD cost from settings."""
        prompt = max(0, int(prompt_tokens))
        completion = max(0, int(completion_tokens))
        prompt_rate, completion_rate = self._rates(provider, decision.tier)
        cost = (
            prompt / _TOKENS_PER_MILLION * prompt_rate
            + completion / _TOKENS_PER_MILLION * completion_rate
        )
        return TokenUsage(
            prompt_tokens=prompt,
            completion_tokens=completion,
            total_tokens=prompt + completion,
            estimated_usd_cost=round(cost, 9),
        )

    def _rates(self, provider: str, tier: str) -> tuple[float, float]:
        settings = self.settings
        if provider == "groq":
            if tier == TIER_STRONG:
                return (
                    settings.groq_strong_prompt_usd_per_1m,
                    settings.groq_strong_completion_usd_per_1m,
                )
            return (
                settings.groq_fast_prompt_usd_per_1m,
                settings.groq_fast_completion_usd_per_1m,
            )
        if provider == "gemini":
            return settings.gemini_prompt_usd_per_1m, settings.gemini_completion_usd_per_1m
        return settings.openrouter_prompt_usd_per_1m, settings.openrouter_completion_usd_per_1m


@lru_cache(maxsize=32)
def _read_prompt(version: str) -> str:
    if not _PROMPT_VERSION_RE.fullmatch(version):
        raise ValueError("Invalid prompt version.")
    path = Path(__file__).resolve().parent / "prompts" / f"{version}.md"
    return path.read_text(encoding="utf-8").strip()


def load_system_prompt(settings: Settings) -> str:
    """Load the versioned system prompt referenced by settings."""
    return _read_prompt(settings.prompt_version)
