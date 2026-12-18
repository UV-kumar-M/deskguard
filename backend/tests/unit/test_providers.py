"""Offline chaos tests for the multi-provider LLM fallback chain (T036).

Every HTTP call is served by httpx.MockTransport; no live network is used.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from typing import Any

import httpx

from app.ai.providers import (
    PROVIDER_GEMINI,
    PROVIDER_GROQ,
    PROVIDER_OPENROUTER,
    ChatMessage,
    LLMProviderChain,
)
from app.core.config import Settings

KEY_GROQ = "unit-groq-key"
KEY_OPENROUTER = "unit-openrouter-key"
KEY_GEMINI = "unit-gemini-key"


def _settings(**overrides: Any) -> Settings:
    defaults: dict[str, Any] = {
        "_env_file": None,
        "APP_ENV": "test",
        "OFFLINE_MODE": False,
        "GROQ_API_KEY": KEY_GROQ,
        "OPENROUTER_API_KEY": KEY_OPENROUTER,
        "GEMINI_API_KEY": KEY_GEMINI,
        "GROQ_MODEL_FAST": "groq-fast",
        "GROQ_MODEL_STRONG": "groq-strong",
        "OPENROUTER_MODEL": "openrouter-model",
        "GEMINI_MODEL": "gemini-model",
        "LLM_TIMEOUT_SECONDS": 0.5,
        "LLM_MAX_RETRIES": 2,
        "LLM_RETRY_BASE_SECONDS": 0.001,
        "LLM_RETRY_MAX_SECONDS": 0.002,
        "LLM_RETRY_AFTER_MAX_SECONDS": 0.05,
        "CB_FAILURE_THRESHOLD": 3,
        "CB_RECOVERY_SECONDS": 60,
    }
    defaults.update(overrides)
    return Settings(**defaults)


def _messages() -> list[ChatMessage]:
    return [ChatMessage(role="user", content="How do I request VPN access?")]


def _models() -> dict[str, str]:
    return {
        PROVIDER_GROQ: "groq-fast",
        PROVIDER_OPENROUTER: "openrouter-model",
        PROVIDER_GEMINI: "gemini-model",
    }


def _openrouter_ok(text: str = "grounded answer") -> dict[str, Any]:
    return {
        "choices": [{"message": {"role": "assistant", "content": text}}],
        "usage": {"prompt_tokens": 12, "completion_tokens": 6},
    }


def _gemini_ok(text: str = "grounded answer") -> dict[str, Any]:
    return {
        "candidates": [{"content": {"parts": [{"text": text}], "role": "model"}}],
        "usageMetadata": {"promptTokenCount": 12, "candidatesTokenCount": 6},
    }


def _provider_of(request: httpx.Request) -> str:
    host = request.url.host or ""
    if "groq" in host:
        return PROVIDER_GROQ
    if "openrouter" in host:
        return PROVIDER_OPENROUTER
    return PROVIDER_GEMINI


class _Recorder:
    def __init__(self) -> None:
        self.hosts: list[str] = []
        self.sleeps: list[float] = []
        self.clock = [0.0]

    def now(self) -> float:
        return self.clock[0]

    async def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)

    def handler_factory(
        self,
        behavior: Callable[[str, int], httpx.Response],
    ) -> Callable[[httpx.Request], httpx.Response]:
        def handler(request: httpx.Request) -> httpx.Response:
            provider = _provider_of(request)
            self.hosts.append(provider)
            return behavior(provider, self.hosts.count(provider))

        return handler

    def chain(
        self,
        behavior: Callable[[str, int], httpx.Response],
        settings: Settings,
    ) -> LLMProviderChain:
        return LLMProviderChain(
            settings,
            transport=httpx.MockTransport(self.handler_factory(behavior)),
            now_fn=self.now,
            sleep_fn=self.sleep,
        )


def test_429_with_retry_after_recovers(reset_circuit_breakers: None) -> None:
    rec = _Recorder()

    def behavior(provider: str, call_no: int) -> httpx.Response:
        if provider == PROVIDER_GROQ and call_no == 1:
            return httpx.Response(429, headers={"Retry-After": "0.01"}, json={"error": "slow"})
        if provider == PROVIDER_GROQ:
            return httpx.Response(200, json=_openrouter_ok("recovered"))
        raise AssertionError("fallback providers must not be called after Groq recovers")

    result = asyncio.run(rec.chain(behavior, _settings()).generate(_messages(), models=_models()))

    assert result.text == "recovered"
    assert result.provider == PROVIDER_GROQ
    assert result.fallback_used == []
    assert rec.hosts == [PROVIDER_GROQ, PROVIDER_GROQ]
    assert 0.01 in rec.sleeps


def test_5xx_retries_then_succeeds(reset_circuit_breakers: None) -> None:
    rec = _Recorder()

    def behavior(provider: str, call_no: int) -> httpx.Response:
        if provider == PROVIDER_GROQ and call_no <= 2:
            return httpx.Response(503, json={"error": "temporarily down"})
        if provider == PROVIDER_GROQ:
            return httpx.Response(200, json=_openrouter_ok("after retries"))
        raise AssertionError("fallback providers must not run after recovery")

    result = asyncio.run(rec.chain(behavior, _settings()).generate(_messages(), models=_models()))

    assert result.text == "after retries"
    assert rec.hosts.count(PROVIDER_GROQ) == 3


def test_circuit_breaker_open_then_cooldown_probe_recovers(reset_circuit_breakers: None) -> None:
    rec = _Recorder()
    settings = _settings(CB_FAILURE_THRESHOLD=1, CB_RECOVERY_SECONDS=60)
    state = {"fail": True}

    def behavior(provider: str, _call_no: int) -> httpx.Response:
        if state["fail"]:
            return httpx.Response(500, json={"error": "down"})
        payload = (
            _gemini_ok("recovered")
            if provider == PROVIDER_GEMINI
            else _openrouter_ok("recovered")
        )
        return httpx.Response(200, json=payload)

    chain = rec.chain(behavior, settings)

    first = asyncio.run(chain.generate(_messages(), models=_models()))
    assert first.degraded is True
    assert set(rec.hosts) == {PROVIDER_GROQ, PROVIDER_OPENROUTER, PROVIDER_GEMINI}

    # Breaker is open: no HTTP call at all on the next request.
    rec.hosts.clear()
    second = asyncio.run(chain.generate(_messages(), models=_models()))
    assert second.degraded is True
    assert rec.hosts == []

    # Cooldown elapsed: a probe is allowed and succeeds, closing the breaker.
    rec.clock[0] += 61.0
    state["fail"] = False
    third = asyncio.run(chain.generate(_messages(), models=_models()))
    assert third.degraded is False
    assert rec.hosts == [PROVIDER_GROQ]


def test_fallback_order_groq_openrouter_gemini(reset_circuit_breakers: None) -> None:
    rec = _Recorder()

    def behavior(provider: str, _call_no: int) -> httpx.Response:
        if provider == PROVIDER_GROQ:
            return httpx.Response(500, json={"error": "groq down"})
        if provider == PROVIDER_OPENROUTER:
            return httpx.Response(200, json=_openrouter_ok("from openrouter"))
        raise AssertionError("Gemini must not be called when OpenRouter succeeds")

    result = asyncio.run(rec.chain(behavior, _settings()).generate(_messages(), models=_models()))

    assert result.provider == PROVIDER_OPENROUTER
    assert result.model == "openrouter-model"
    assert result.fallback_used == [PROVIDER_GROQ]
    assert PROVIDER_GEMINI not in rec.hosts


def test_gemini_is_final_fallback(reset_circuit_breakers: None) -> None:
    rec = _Recorder()

    def behavior(provider: str, _call_no: int) -> httpx.Response:
        if provider == PROVIDER_GEMINI:
            return httpx.Response(200, json=_gemini_ok("from gemini"))
        return httpx.Response(500, json={"error": "down"})

    result = asyncio.run(rec.chain(behavior, _settings()).generate(_messages(), models=_models()))

    assert result.provider == PROVIDER_GEMINI
    assert result.fallback_used == [PROVIDER_GROQ, PROVIDER_OPENROUTER]


def test_all_providers_fail_returns_degraded_without_secrets(
    reset_circuit_breakers: None, caplog: Any
) -> None:
    rec = _Recorder()

    def behavior(_provider: str, _call_no: int) -> httpx.Response:
        return httpx.Response(500, json={"error": "down"})

    with caplog.at_level(logging.WARNING):
        result = asyncio.run(
            rec.chain(behavior, _settings()).generate(_messages(), models=_models())
        )

    assert result.degraded is True
    assert result.provider == "offline"
    assert result.text
    assert set(result.fallback_used) == {PROVIDER_GROQ, PROVIDER_OPENROUTER, PROVIDER_GEMINI}
    assert KEY_GROQ not in caplog.text
    assert KEY_OPENROUTER not in caplog.text
    assert KEY_GEMINI not in caplog.text


def test_timeout_on_primary_falls_back(reset_circuit_breakers: None) -> None:
    rec = _Recorder()

    def behavior(provider: str, _call_no: int) -> httpx.Response:
        if provider == PROVIDER_GROQ:
            raise httpx.TimeoutException("timed out")
        return httpx.Response(200, json=_openrouter_ok("timeout recovered"))

    result = asyncio.run(rec.chain(behavior, _settings()).generate(_messages(), models=_models()))

    assert result.provider == PROVIDER_OPENROUTER
    assert result.fallback_used == [PROVIDER_GROQ]


def test_no_duplicate_side_effects_after_retry(reset_circuit_breakers: None) -> None:
    rec = _Recorder()

    def behavior(provider: str, call_no: int) -> httpx.Response:
        if provider == PROVIDER_GROQ and call_no == 1:
            return httpx.Response(429, headers={"Retry-After": "0"}, json={"error": "slow"})
        return httpx.Response(200, json=_openrouter_ok("single effect"))

    result = asyncio.run(rec.chain(behavior, _settings()).generate(_messages(), models=_models()))

    assert result.text == "single effect"
    assert rec.hosts == [PROVIDER_GROQ, PROVIDER_GROQ]


def test_offline_mode_disables_all_providers_without_http(reset_circuit_breakers: None) -> None:
    rec = _Recorder()

    def behavior(_provider: str, _call_no: int) -> httpx.Response:
        raise AssertionError("offline mode must not issue HTTP requests")

    result = asyncio.run(
        rec.chain(behavior, _settings(OFFLINE_MODE=True)).generate(_messages(), models=_models())
    )

    assert result.degraded is True
    assert rec.hosts == []


def test_non_transient_4xx_is_not_retried(reset_circuit_breakers: None) -> None:
    rec = _Recorder()

    def behavior(provider: str, _call_no: int) -> httpx.Response:
        if provider == PROVIDER_GROQ:
            return httpx.Response(401, json={"error": "bad key"})
        return httpx.Response(200, json=_openrouter_ok("after auth error"))

    result = asyncio.run(rec.chain(behavior, _settings()).generate(_messages(), models=_models()))

    assert result.provider == PROVIDER_OPENROUTER
    assert rec.hosts.count(PROVIDER_GROQ) == 1


def test_groq_gpt_oss_sets_reasoning_effort_and_logs_finish_reason_length(
    reset_circuit_breakers: None, caplog: Any
) -> None:
    import json

    seen_payloads: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_payloads.append(json.loads(request.content.decode("utf-8")))
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {"role": "assistant", "content": "Cut off"},
                        "finish_reason": "length",
                    }
                ],
                "usage": {"prompt_tokens": 120, "completion_tokens": 2048},
            },
        )

    settings = _settings(
        GROQ_MODEL_FAST="openai/gpt-oss-20b",
        OPENROUTER_API_KEY="",
        GEMINI_API_KEY="",
    )
    chain = LLMProviderChain(settings, transport=httpx.MockTransport(handler))
    with caplog.at_level(logging.WARNING):
        result = asyncio.run(
            chain.generate(
                _messages(),
                models={PROVIDER_GROQ: "openai/gpt-oss-20b"},
            )
        )

    assert seen_payloads[0]["reasoning_effort"] == "low"
    assert seen_payloads[0]["max_tokens"] == 2048
    assert result.finish_reason == "length"
    assert any(r.message == "llm_output_truncated" for r in caplog.records)
