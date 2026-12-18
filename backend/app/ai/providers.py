"""Multi-provider LLM adapters with retry, circuit breaker, and safe fallback.

Pipeline: Groq -> OpenRouter -> Gemini. All HTTP traffic goes through an
injectable ``httpx.AsyncBaseTransport`` so offline tests never touch the network.
Secrets are only placed in request headers and never included in log records or
error messages.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import threading
import time
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

import httpx
from tenacity import AsyncRetrying, retry_if_exception_type, stop_after_attempt
from tenacity.wait import wait_random_exponential

from app.core.config import Settings
from app.observability.logging import set_log_metadata
from app.observability.otel import start_span

_LOGGER = logging.getLogger(__name__)

PROVIDER_GROQ = "groq"
PROVIDER_OPENROUTER = "openrouter"
PROVIDER_GEMINI = "gemini"
PROVIDER_OFFLINE = "offline"

PROVIDER_ORDER: tuple[str, ...] = (PROVIDER_GROQ, PROVIDER_OPENROUTER, PROVIDER_GEMINI)

_GROQ_ENDPOINT = "https://api.groq.com/openai/v1/chat/completions"
_OPENROUTER_ENDPOINT = "https://openrouter.ai/api/v1/chat/completions"
_GEMINI_ENDPOINT = (
    "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
)
_RETRY_AFTER_RE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*$")

SAFE_FALLBACK_TEXT = (
    "I'm temporarily unable to reach my reasoning providers. I can still answer policy "
    "questions from the local policy index; please try again shortly."
)


class ProviderError(Exception):
    """Base class for provider failures (carries no secret material)."""


class TransientProviderError(ProviderError):
    """Retryable 429/5xx/timeout failure."""

    def __init__(
        self,
        provider: str,
        status: int | None = None,
        *,
        retry_after: float | None = None,
    ) -> None:
        super().__init__(f"transient failure for {provider}")
        self.provider = provider
        self.status = status
        self.retry_after = retry_after


class PermanentProviderError(ProviderError):
    """Non-retryable configuration/parse/auth failure."""

    def __init__(self, provider: str, reason: str):
        super().__init__(f"{provider}: {reason}")
        self.provider = provider
        self.reason = reason


class CircuitOpenError(ProviderError):
    """Raised internally when a provider's circuit breaker is open."""

    def __init__(self, provider: str):
        super().__init__(f"circuit open for {provider}")
        self.provider = provider


@dataclass(frozen=True, slots=True)
class ChatMessage:
    """A single chat message passed to a provider."""

    role: str
    content: str

    def to_dict(self) -> dict[str, str]:
        return {"role": self.role, "content": self.content}


@dataclass(slots=True)
class CompletionResult:
    """Provider response plus reliability metadata for the agent/router."""

    text: str
    provider: str
    model: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    latency_ms: float = 0.0
    fallback_used: list[str] = field(default_factory=list)
    degraded: bool = False
    provider_errors: list[str] = field(default_factory=list)
    tool_calls: list[ProviderToolCall] = field(default_factory=list)
    finish_reason: str | None = None

    @property
    def total_tokens(self) -> int:
        return max(0, self.prompt_tokens) + max(0, self.completion_tokens)


@dataclass(frozen=True, slots=True)
class ProviderToolCall:
    """A validated OpenAI-compatible function call returned by a provider."""

    id: str
    name: str
    arguments: dict[str, Any]


@dataclass(slots=True)
class _CircuitBreaker:
    """Per-provider closed/open/half-open breaker driven by an injectable clock."""

    failure_threshold: int
    recovery_seconds: float
    failures: int = 0
    opened_at: float | None = None

    def is_open(self, now: float) -> bool:
        if self.opened_at is None:
            return False
        if now - self.opened_at >= self.recovery_seconds:
            # Half-open: allow one probe; failures re-open immediately.
            self.opened_at = None
            return False
        return True

    def record_success(self) -> None:
        self.failures = 0
        self.opened_at = None

    def record_failure(self, now: float) -> None:
        self.failures += 1
        if self.failures >= self.failure_threshold:
            self.opened_at = now


_breakers: dict[str, _CircuitBreaker] = {}
_breakers_lock = threading.Lock()


def reset_circuit_breakers() -> None:
    """Clear breaker state (test helper and safe runtime reset)."""
    with _breakers_lock:
        _breakers.clear()


def _breaker(settings: Settings, provider: str) -> _CircuitBreaker:
    with _breakers_lock:
        breaker = _breakers.get(provider)
        if breaker is None:
            breaker = _CircuitBreaker(
                failure_threshold=settings.cb_failure_threshold,
                recovery_seconds=float(settings.cb_recovery_seconds),
            )
            _breakers[provider] = breaker
        return breaker


def _parse_retry_after(value: str | None, *, max_seconds: float) -> float | None:
    if not value:
        return None
    match = _RETRY_AFTER_RE.match(value)
    if match is None:
        return None
    return min(float(match.group(1)), max_seconds)


class LLMProviderChain:
    """Ordered provider chain with tenacity retries and per-provider breakers."""

    def __init__(
        self,
        settings: Settings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        now_fn: Callable[[], float] = time.monotonic,
        sleep_fn: Callable[[float], Awaitable[None]] | None = None,
    ) -> None:
        self.settings = settings
        self.transport = transport
        self.now_fn = now_fn
        self.sleep_fn = sleep_fn or asyncio.sleep

    async def generate(
        self,
        messages: list[ChatMessage],
        *,
        models: Mapping[str, str] | None = None,
        tier: str = "cheap",
        tools: list[dict[str, Any]] | None = None,
        tool_choice: str | dict[str, Any] | None = None,
        prompt_version: str = "assistant_v1",
        request_id: str | None = None,
    ) -> CompletionResult:
        """Return the first successful completion, or a safe degraded result."""
        if not messages:
            return self._degraded([])

        started = time.perf_counter()
        fallback_used: list[str] = []
        errors: list[str] = []
        selected_models = dict(models or {})

        for provider in PROVIDER_ORDER:
            if not self._configured(provider):
                continue
            breaker = _breaker(self.settings, provider)
            if breaker.is_open(self.now_fn()):
                errors.append(provider)
                fallback_used.append(provider)
                _LOGGER.warning("provider_circuit_open", extra={"provider": provider})
                continue

            model = selected_models.get(provider) or self._default_model(provider, tier)
            try:
                result = await self._with_retry(
                    provider,
                    model,
                    messages,
                    tools=tools,
                    tool_choice=tool_choice,
                    prompt_version=prompt_version,
                    request_id=request_id,
                    fallback_used=bool(fallback_used),
                )
            except ProviderError:
                breaker.record_failure(self.now_fn())
                errors.append(provider)
                fallback_used.append(provider)
                _LOGGER.warning("provider_failed", extra={"provider": provider})
                continue

            breaker.record_success()
            result.fallback_used = list(fallback_used)
            result.provider_errors = errors
            result.latency_ms = round((time.perf_counter() - started) * 1000, 3)
            return result

        degraded = self._degraded(fallback_used)
        degraded.provider_errors = errors
        degraded.latency_ms = round((time.perf_counter() - started) * 1000, 3)
        return degraded

    def _degraded(self, attempted: list[str]) -> CompletionResult:
        return CompletionResult(
            text=SAFE_FALLBACK_TEXT,
            provider=PROVIDER_OFFLINE,
            model="offline-safe-fallback",
            degraded=True,
            fallback_used=list(attempted),
        )

    def _configured(self, provider: str) -> bool:
        if self.settings.offline_mode:
            return False
        key = {
            PROVIDER_GROQ: self.settings.groq_api_key,
            PROVIDER_OPENROUTER: self.settings.openrouter_api_key,
            PROVIDER_GEMINI: self.settings.gemini_api_key,
        }[provider]
        return bool(key.get_secret_value().strip())

    def _default_model(self, provider: str, tier: str) -> str:
        if provider == PROVIDER_GROQ:
            return (
                self.settings.groq_model_strong
                if tier == "strong"
                else self.settings.groq_model_fast
            )
        if provider == PROVIDER_OPENROUTER:
            return self.settings.openrouter_model
        return self.settings.gemini_model

    async def _with_retry(
        self,
        provider: str,
        model: str,
        messages: list[ChatMessage],
        *,
        tools: list[dict[str, Any]] | None = None,
        tool_choice: str | dict[str, Any] | None = None,
        prompt_version: str,
        request_id: str | None,
        fallback_used: bool,
    ) -> CompletionResult:
        def wait(retry_state: Any) -> float:
            exc = retry_state.outcome.exception() if retry_state.outcome is not None else None
            if isinstance(exc, TransientProviderError) and exc.retry_after is not None:
                return exc.retry_after
            return wait_random_exponential(
                multiplier=self.settings.llm_retry_base_seconds,
                max=self.settings.llm_retry_max_seconds,
            )(retry_state)

        retrying = AsyncRetrying(
            stop=stop_after_attempt(self.settings.llm_max_retries + 1),
            wait=wait,
            retry=retry_if_exception_type(TransientProviderError),
            sleep=self.sleep_fn,
            reraise=True,
        )
        async for attempt in retrying:
            with attempt:
                return await self._request_once(
                    provider,
                    model,
                    messages,
                    tools=tools,
                    tool_choice=tool_choice,
                    prompt_version=prompt_version,
                    request_id=request_id,
                    fallback_used=fallback_used,
                )
        raise PermanentProviderError(provider, "retry loop exhausted")

    async def _request_once(
        self,
        provider: str,
        model: str,
        messages: list[ChatMessage],
        *,
        tools: list[dict[str, Any]] | None = None,
        tool_choice: str | dict[str, Any] | None = None,
        prompt_version: str,
        request_id: str | None,
        fallback_used: bool,
    ) -> CompletionResult:
        started = time.perf_counter()
        set_log_metadata(
            prompt_version=prompt_version,
            model_used=model,
            fallback_used=fallback_used,
            latency_ms=0.0,
        )
        metadata = {
            "deskguard.request_id": request_id or "",
            "deskguard.prompt_version": prompt_version,
            "deskguard.model_used": model,
            "deskguard.fallback_used": fallback_used,
        }
        with start_span("llm.request", attributes=metadata) as span:
            try:
                result = await self._request_once_impl(
                    provider,
                    model,
                    messages,
                    tools=tools,
                    tool_choice=tool_choice,
                    prompt_version=prompt_version,
                    fallback_used=fallback_used,
                )
            except ProviderError:
                latency_ms = round((time.perf_counter() - started) * 1000, 3)
                span.set_attribute("deskguard.latency_ms", latency_ms)
                set_log_metadata(
                    prompt_version=prompt_version,
                    model_used=model,
                    fallback_used=fallback_used,
                    latency_ms=latency_ms,
                )
                _LOGGER.warning(
                    "llm_request_failed",
                    extra={
                        "event": "llm_request_failed",
                        "provider": provider,
                        "model_used": model,
                        "prompt_version": prompt_version,
                        "fallback_used": fallback_used,
                        "latency_ms": latency_ms,
                    },
                )
                raise

            latency_ms = round((time.perf_counter() - started) * 1000, 3)
            span.set_attribute("deskguard.latency_ms", latency_ms)
            set_log_metadata(
                prompt_version=prompt_version,
                model_used=model,
                fallback_used=fallback_used,
                latency_ms=latency_ms,
            )
            _LOGGER.info(
                "llm_request_complete",
                extra={
                    "event": "llm_request_complete",
                    "provider": provider,
                    "model_used": model,
                    "prompt_version": prompt_version,
                    "fallback_used": fallback_used,
                    "latency_ms": latency_ms,
                    "finish_reason": result.finish_reason or "unknown",
                    "prompt_tokens": result.prompt_tokens,
                    "completion_tokens": result.completion_tokens,
                },
            )
            if result.finish_reason == "length":
                _LOGGER.warning(
                    "llm_output_truncated",
                    extra={
                        "event": "llm_output_truncated",
                        "provider": provider,
                        "model_used": model,
                        "prompt_tokens": result.prompt_tokens,
                        "completion_tokens": result.completion_tokens,
                    },
                )
            return result

    async def _request_once_impl(
        self,
        provider: str,
        model: str,
        messages: list[ChatMessage],
        *,
        tools: list[dict[str, Any]] | None = None,
        tool_choice: str | dict[str, Any] | None = None,
        prompt_version: str,
        fallback_used: bool,
    ) -> CompletionResult:
        request = self._build_request(
            provider, model, messages, tools=tools, tool_choice=tool_choice
        )
        try:
            async with httpx.AsyncClient(
                transport=self.transport,
                timeout=httpx.Timeout(self.settings.llm_timeout_seconds),
            ) as client:
                response = await client.send(request)
        except httpx.TimeoutException as exc:
            raise TransientProviderError(provider) from exc
        except httpx.HTTPError as exc:
            raise PermanentProviderError(provider, "http error") from exc

        status = response.status_code
        if status == 429 or status >= 500:
            retry_after = _parse_retry_after(
                response.headers.get("Retry-After"),
                max_seconds=self.settings.llm_retry_after_max_seconds,
            )
            _LOGGER.warning(
                "provider_http_error",
                extra={
                    "provider": provider,
                    "model": model,
                    "model_used": model,
                    "prompt_version": prompt_version,
                    "fallback_used": fallback_used,
                    "status_code": status,
                },
            )
            raise TransientProviderError(provider, status=status, retry_after=retry_after)
        if status >= 400:
            _LOGGER.warning(
                "provider_http_error",
                extra={
                    "provider": provider,
                    "model": model,
                    "model_used": model,
                    "prompt_version": prompt_version,
                    "fallback_used": fallback_used,
                    "status_code": status,
                },
            )
            raise PermanentProviderError(provider, "request rejected")

        try:
            payload = response.json()
            text, prompt_tokens, completion_tokens, tool_calls, finish_reason = (
                self._parse_response(provider, payload)
            )
        except (ValueError, TypeError, KeyError, IndexError) as exc:
            raise PermanentProviderError(provider, "invalid response") from exc

        return CompletionResult(
            text=text,
            provider=provider,
            model=model,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            tool_calls=tool_calls,
            finish_reason=finish_reason,
        )

    def _build_request(
        self,
        provider: str,
        model: str,
        messages: list[ChatMessage],
        *,
        tools: list[dict[str, Any]] | None = None,
        tool_choice: str | dict[str, Any] | None = None,
    ) -> httpx.Request:
        if provider == PROVIDER_GEMINI:
            contents = [
                {
                    "role": "user" if msg.role == "user" else "model",
                    "parts": [{"text": msg.content}],
                }
                for msg in messages
            ]
            payload: dict[str, Any] = {
                "contents": contents,
                "generationConfig": {
                    "temperature": self.settings.llm_temperature,
                    "maxOutputTokens": self.settings.llm_max_output_tokens,
                },
            }
            url = _GEMINI_ENDPOINT.format(model=model)
            return httpx.Request(
                "POST",
                url,
                headers={"x-goog-api-key": self.settings.gemini_api_key.get_secret_value()},
                json=payload,
            )

        payload = {
            "model": model,
            "messages": [msg.to_dict() for msg in messages],
            "temperature": self.settings.llm_temperature,
            "max_tokens": self.settings.llm_max_output_tokens,
        }
        # Groq/OpenAI-compatible: omit tool fields when tools are disabled.
        # Sending tool_choice="none" with no tools causes 400 on some providers.
        if tools:
            payload["tools"] = tools
            if tool_choice is not None and tool_choice != "none":
                payload["tool_choice"] = tool_choice
        # When tool_choice is explicitly "none" or no tools are allowed, omit both keys.
        if provider == PROVIDER_GROQ:
            url = _GROQ_ENDPOINT
            headers = {
                "Authorization": f"Bearer {self.settings.groq_api_key.get_secret_value()}"
            }
            if self.settings.groq_reasoning_effort and "gpt-oss" in model.lower():
                payload["reasoning_effort"] = self.settings.groq_reasoning_effort
        else:
            url = _OPENROUTER_ENDPOINT
            headers = {
                "Authorization": f"Bearer {self.settings.openrouter_api_key.get_secret_value()}"
            }
        return httpx.Request("POST", url, headers=headers, json=payload)

    @staticmethod
    def _parse_response(
        provider: str, payload: dict[str, Any]
    ) -> tuple[str, int, int, list[ProviderToolCall], str | None]:
        if provider == PROVIDER_GEMINI:
            candidates = payload["candidates"]
            parts = candidates[0]["content"]["parts"]
            text = "".join(
                (part.get("text") or "")
                for part in parts
                if isinstance(part, dict)
            ).strip()
            finish_reason = candidates[0].get("finishReason")
            usage = payload.get("usageMetadata") or {}
            prompt_tokens = int(usage.get("promptTokenCount", 0))
            completion_tokens = int(usage.get("candidatesTokenCount", 0))
            if not text:
                raise PermanentProviderError(provider, "empty response")
            return (
                text,
                prompt_tokens,
                completion_tokens,
                [],
                str(finish_reason) if finish_reason is not None else None,
            )

        choices = payload["choices"]
        message = choices[0].get("message") or {}
        finish_reason = choices[0].get("finish_reason")
        content = message.get("content")
        if isinstance(content, list):
            text = "".join(
                (part.get("text") or "") for part in content if isinstance(part, dict)
            ).strip()
        elif content is None or isinstance(content, str):
            text = (content or "").strip()
        else:
            text = str(content).strip()
        raw_tool_calls = message.get("tool_calls") or []
        if not isinstance(raw_tool_calls, list):
            raise TypeError("invalid tool calls")
        tool_calls: list[ProviderToolCall] = []
        for raw_call in raw_tool_calls:
            if not isinstance(raw_call, dict):
                raise TypeError("invalid tool call")
            function = raw_call.get("function")
            if not isinstance(function, dict):
                raise TypeError("invalid tool function")
            name = function.get("name")
            raw_arguments = function.get("arguments", "{}")
            if isinstance(raw_arguments, str):
                arguments = json.loads(raw_arguments)
            elif isinstance(raw_arguments, dict):
                arguments = raw_arguments
            else:
                raise TypeError("invalid tool arguments")
            if not isinstance(name, str) or not name or not isinstance(arguments, dict):
                raise TypeError("invalid tool call")
            tool_calls.append(
                ProviderToolCall(
                    id=str(raw_call.get("id") or ""),
                    name=name,
                    arguments=arguments,
                )
            )
        usage = payload.get("usage") or {}
        prompt_tokens = int(usage.get("prompt_tokens", 0))
        completion_tokens = int(usage.get("completion_tokens", 0))
        if not text and not tool_calls:
            raise PermanentProviderError(provider, "empty response")
        return (
            text,
            prompt_tokens,
            completion_tokens,
            tool_calls,
            str(finish_reason) if finish_reason is not None else None,
        )
