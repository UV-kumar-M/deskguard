"""Security regression tests: Gemini API keys must never appear in URLs or logs."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import httpx

from app.ai.providers import PROVIDER_GEMINI, ChatMessage, LLMProviderChain
from app.ai.rag import ingest as ingest_mod
from app.ai.rag import retriever as retriever_mod
from app.core.config import Settings
from app.observability.logging import configure_logging

GEMINI_KEY = "unit-gemini-secret-key"


def _settings(**overrides: Any) -> Settings:
    defaults: dict[str, Any] = {
        "_env_file": None,
        "APP_ENV": "test",
        "OFFLINE_MODE": False,
        "GROQ_API_KEY": "",
        "OPENROUTER_API_KEY": "",
        "GEMINI_API_KEY": GEMINI_KEY,
        "GEMINI_MODEL": "gemini-test-model",
        "GEMINI_EMBEDDING_MODEL": "gemini-embed-test",
        "LLM_MAX_RETRIES": 0,
        "LLM_TIMEOUT_SECONDS": 0.5,
    }
    defaults.update(overrides)
    return Settings(**defaults)


def test_gemini_provider_uses_header_not_query_key(caplog: Any) -> None:
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["headers"] = dict(request.headers)
        return httpx.Response(
            200,
            json={
                "candidates": [{"content": {"parts": [{"text": "ok"}], "role": "model"}}],
                "usageMetadata": {"promptTokenCount": 1, "candidatesTokenCount": 1},
            },
        )

    chain = LLMProviderChain(
        _settings(),
        transport=httpx.MockTransport(handler),
    )
    with caplog.at_level(logging.INFO):
        result = asyncio.run(
            chain.generate(
                [ChatMessage(role="user", content="hello")],
                models={PROVIDER_GEMINI: "gemini-test-model"},
            )
        )

    assert result.text == "ok"
    assert "key=" not in seen["url"]
    assert GEMINI_KEY not in seen["url"]
    assert seen["headers"].get("x-goog-api-key") == GEMINI_KEY
    assert GEMINI_KEY not in caplog.text


def test_gemini_provider_error_log_has_no_key_or_response_excerpt(caplog: Any) -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={"error": {"message": "model not found"}})

    chain = LLMProviderChain(
        _settings(),
        transport=httpx.MockTransport(handler),
    )
    with caplog.at_level(logging.WARNING):
        result = asyncio.run(
            chain.generate(
                [ChatMessage(role="user", content="hello")],
                models={PROVIDER_GEMINI: "gemini-test-model"},
            )
        )

    assert result.degraded is True
    records = [r for r in caplog.records if r.message == "provider_http_error"]
    assert records
    record = records[0]
    assert record.provider == PROVIDER_GEMINI
    assert record.model == "gemini-test-model"
    assert record.status_code == 404
    assert not hasattr(record, "error_excerpt")
    assert "model not found" not in caplog.text
    assert GEMINI_KEY not in caplog.text


def test_embedding_calls_use_header_not_query_key(monkeypatch: Any, caplog: Any) -> None:
    settings = _settings()
    seen: list[dict[str, Any]] = []

    def fake_post(
        url: str,
        *,
        headers: dict[str, str] | None = None,
        params: dict[str, Any] | None = None,
        json: Any = None,
        timeout: Any = None,
    ) -> httpx.Response:
        seen.append({"url": url, "headers": headers or {}, "params": params or {}, "json": json})
        request = httpx.Request("POST", url, headers=headers, params=params)
        if "batchEmbedContents" in url:
            reqs = (json or {}).get("requests", [])
            return httpx.Response(
                200,
                request=request,
                json={"embeddings": [{"values": [0.1, 0.2]} for _ in reqs]},
            )
        return httpx.Response(200, request=request, json={"embedding": {"values": [0.1, 0.2]}})

    # Functions import httpx locally, so patch the httpx module function.
    monkeypatch.setattr(httpx, "post", fake_post)

    with caplog.at_level(logging.INFO):
        vec = retriever_mod._embed_query("vpn policy", settings)
        batch = ingest_mod._embed_texts(["doc one", "doc two"], settings)

    assert vec == [0.1, 0.2]
    assert len(batch) == 2
    assert len(seen) == 2
    for call in seen:
        assert "key=" not in call["url"]
        assert GEMINI_KEY not in call["url"]
        assert call["headers"].get("x-goog-api-key") == GEMINI_KEY
        assert call["params"] == {}
    assert GEMINI_KEY not in caplog.text


def test_configure_logging_sets_httpx_levels() -> None:
    configure_logging("INFO")
    assert logging.getLogger("httpx").level == logging.WARNING
    assert logging.getLogger("httpcore").level == logging.WARNING
