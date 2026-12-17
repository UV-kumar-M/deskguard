"""Thread-safe in-memory daily metrics tracker."""

from __future__ import annotations

import threading
from collections import defaultdict
from datetime import UTC, date, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class MetricsSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    date: str
    total_requests: int = 0
    errors: int = 0
    avg_latency_ms: float = 0.0
    p95_latency_ms: float = 0.0
    tokens: int = 0
    estimated_usd_cost: float = 0.0
    fallback_count: int = 0
    provider_counts: dict[str, int] = Field(
        default_factory=lambda: {"groq": 0, "openrouter": 0, "gemini": 0, "offline": 0}
    )


class DailyMetricsTracker:
    """Accumulate current-day request/latency/provider metrics in memory."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._date: date = datetime.now(UTC).date()
        self._latencies: list[float] = []
        self._total_requests = 0
        self._errors = 0
        self._tokens = 0
        self._estimated_usd_cost = 0.0
        self._fallback_count = 0
        self._provider_counts: dict[str, int] = defaultdict(
            int,
            {"groq": 0, "openrouter": 0, "gemini": 0, "offline": 0},
        )

    def _rollover_if_needed(self, now: date) -> None:
        if now != self._date:
            self._date = now
            self._latencies.clear()
            self._total_requests = 0
            self._errors = 0
            self._tokens = 0
            self._estimated_usd_cost = 0.0
            self._fallback_count = 0
            self._provider_counts = defaultdict(
                int,
                {"groq": 0, "openrouter": 0, "gemini": 0, "offline": 0},
            )

    def record_request(
        self,
        *,
        latency_ms: float,
        is_error: bool = False,
        tokens: int = 0,
        estimated_usd_cost: float = 0.0,
        fallback_used: bool = False,
        provider: str | None = None,
    ) -> None:
        with self._lock:
            self._rollover_if_needed(datetime.now(UTC).date())
            self._total_requests += 1
            self._latencies.append(max(0.0, float(latency_ms)))
            if is_error:
                self._errors += 1
            self._tokens += max(0, int(tokens))
            self._estimated_usd_cost += max(0.0, float(estimated_usd_cost))
            if fallback_used:
                self._fallback_count += 1
            if provider:
                self._provider_counts[provider] += 1

    def summary(self) -> MetricsSummary:
        with self._lock:
            self._rollover_if_needed(datetime.now(UTC).date())
            count = len(self._latencies)
            avg = sum(self._latencies) / count if count else 0.0
            p95 = 0.0
            if count:
                ordered = sorted(self._latencies)
                # Nearest-rank p95.
                idx = max(0, min(count - 1, int(0.95 * count + 0.999) - 1))
                p95 = ordered[idx]
            provider_counts: dict[str, int] = {
                "groq": self._provider_counts["groq"],
                "openrouter": self._provider_counts["openrouter"],
                "gemini": self._provider_counts["gemini"],
                "offline": self._provider_counts["offline"],
            }
            for key, value in self._provider_counts.items():
                if key not in provider_counts:
                    provider_counts[key] = value
            return MetricsSummary(
                date=self._date.isoformat(),
                total_requests=self._total_requests,
                errors=self._errors,
                avg_latency_ms=round(avg, 3),
                p95_latency_ms=round(p95, 3),
                tokens=self._tokens,
                estimated_usd_cost=round(self._estimated_usd_cost, 6),
                fallback_count=self._fallback_count,
                provider_counts=provider_counts,
            )


daily_metrics = DailyMetricsTracker()


def __getattr__(name: str) -> Any:
    """Compatibility alias for callers using MetricsTracker."""
    if name == "MetricsTracker":
        return DailyMetricsTracker
    raise AttributeError(name)
