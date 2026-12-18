"""Offline observability schema, correlation, privacy, and metrics tests."""

from __future__ import annotations

import asyncio
import io
import json
import logging
import re

import httpx
from fastapi.testclient import TestClient

from app.ai.providers import PROVIDER_GEMINI, ChatMessage, LLMProviderChain
from app.core.config import Settings
from app.observability.logging import JsonLogFormatter, clear_log_context, set_log_context
from app.observability.metrics import DailyMetricsTracker
from app.observability.otel import _http_traces_endpoint, configure_otel

TEST_PASSWORD = "OfflineTestPassword123!"
LOG_FIELDS = {
    "trace_id",
    "span_id",
    "request_id",
    "prompt_version",
    "model_used",
    "fallback_used",
    "latency_ms",
}


def test_json_logs_are_correlated_private_and_metrics_count_requests(
    phase4_client: tuple[TestClient, object, Settings],
    monkeypatch,
) -> None:
    client, sessions, settings = phase4_client
    import app.ai.agent as agent_module
    import app.main as main_module
    import app.routers.chat as chat_router_module
    import app.routers.metrics as metrics_module

    tracker = DailyMetricsTracker()
    monkeypatch.setattr(agent_module, "daily_metrics", tracker)
    monkeypatch.setattr(chat_router_module, "daily_metrics", tracker)
    monkeypatch.setattr(main_module, "daily_metrics", tracker)
    monkeypatch.setattr(metrics_module, "daily_metrics", tracker)
    monkeypatch.setattr(main_module, "SessionLocal", sessions)

    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(JsonLogFormatter())
    root = logging.getLogger()
    root.addHandler(handler)
    previous_level = root.level
    root.setLevel(logging.INFO)
    try:
        health = client.get("/health")
        assert health.status_code == 200
        assert tracker.summary().total_requests == 1

        admin_login = client.post(
            "/api/auth/login",
            json={"email": "admin@company.com", "password": TEST_PASSWORD},
        )
        assert admin_login.status_code == 200
        admin_token = admin_login.json()["access_token"]

        metrics = client.get(
            "/metrics/summary",
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        assert metrics.status_code == 200
        assert metrics.json()["total_requests"] == 2

        employee_login = client.post(
            "/api/auth/login",
            json={"email": "alice@company.com", "password": TEST_PASSWORD},
        )
        assert employee_login.status_code == 200
        employee_token = employee_login.json()["access_token"]
        private_email = "jane.private@example.test"
        chat = client.post(
            "/api/chat",
            headers={
                "Authorization": f"Bearer {employee_token}",
                "X-Request-ID": private_email,
            },
            json={"message": f"What is the VPN policy? My email is {private_email}."},
        )
        assert chat.status_code == 200
        assert re.fullmatch(r"[0-9a-f]{32}", chat.headers["X-Request-ID"])
        assert tracker.summary().total_requests == 5
        assert tracker.summary().provider_counts["offline"] == 1
        stream_chat = client.post(
            "/api/chat",
            headers={
                "Authorization": f"Bearer {employee_token}",
                "Accept": "text/event-stream",
            },
            json={"message": "What is the VPN policy?", "stream": True},
        )
        assert stream_chat.status_code == 200
        assert tracker.summary().total_requests == 6
        unmatched = client.get(f"/people/{private_email}")
        assert unmatched.status_code == 404
        assert tracker.summary().total_requests == 7

        lines = [json.loads(line) for line in stream.getvalue().splitlines() if line]
        request_line = next(
            line
            for line in lines
            if line.get("event") == "request_complete" and line["path"] == "/health"
        )
        assert LOG_FIELDS <= request_line.keys()
        assert request_line["request_id"] == health.headers["X-Request-ID"]
        assert request_line["trace_id"] == health.headers["X-Trace-ID"]
        assert request_line["span_id"] == health.headers["X-Span-ID"]
        assert request_line["prompt_version"] == settings.prompt_version
        assert request_line["latency_ms"] >= 0

        assistant_line = next(line for line in lines if line.get("event") == "assistant_response")
        assert LOG_FIELDS <= assistant_line.keys()
        assert assistant_line["trace_id"] == chat.headers["X-Trace-ID"]
        assert assistant_line["request_id"] == chat.headers["X-Request-ID"]
        assert assistant_line["prompt_version"] == chat.json()["prompt_version"]

        tool_line = next(line for line in lines if line.get("event") == "tool_call_complete")
        assert LOG_FIELDS <= tool_line.keys()
        assert tool_line["trace_id"] == chat.headers["X-Trace-ID"]
        assert tool_line["request_id"] == chat.headers["X-Request-ID"]

        complete_metrics = [
            line for line in lines if line.get("event") == "request_complete"
        ]
        assert all(LOG_FIELDS <= line.keys() for line in complete_metrics)
        assert private_email not in stream.getvalue()
        assert TEST_PASSWORD not in stream.getvalue()
        assert "x-goog-api-key" not in stream.getvalue().lower()
    finally:
        root.removeHandler(handler)
        root.setLevel(previous_level)
        handler.close()


def test_otlp_exporter_is_disabled_in_offline_test_settings() -> None:
    settings = Settings(
        _env_file=None,
        APP_ENV="test",
        OFFLINE_MODE=True,
        OTEL_EXPORTER_OTLP_ENDPOINT="http://jaeger:4317",
    )
    assert configure_otel(settings) is False


def test_otlp_http_endpoint_uses_standard_trace_path() -> None:
    assert _http_traces_endpoint("http://jaeger:4318") == (
        "http://jaeger:4318/v1/traces"
    )
    assert _http_traces_endpoint("http://jaeger:4318/v1/traces") == (
        "http://jaeger:4318/v1/traces"
    )


def test_llm_log_has_trace_metadata_and_never_logs_prompt_or_key() -> None:
    key = "test-gemini-api-secret"
    private_email = "jane.private@example.test"
    settings = Settings(
        _env_file=None,
        APP_ENV="test",
        OFFLINE_MODE=False,
        GROQ_API_KEY="",
        OPENROUTER_API_KEY="",
        GEMINI_API_KEY=key,
        GEMINI_MODEL="gemini-test",
        LLM_MAX_RETRIES=0,
    )

    def mock_response(request: httpx.Request) -> httpx.Response:
        assert request.headers["x-goog-api-key"] == key
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {"content": {"parts": [{"text": "safe response"}], "role": "model"}}
                ],
                "usageMetadata": {"promptTokenCount": 2, "candidatesTokenCount": 2},
            },
        )

    stream = io.StringIO()
    stream_handler = logging.StreamHandler(stream)
    stream_handler.setFormatter(JsonLogFormatter())
    root = logging.getLogger()
    root.addHandler(stream_handler)
    previous_level = root.level
    root.setLevel(logging.INFO)
    request_id = "1" * 32
    trace_id = "2" * 32
    span_id = "3" * 16
    set_log_context(
        request_id=request_id,
        trace_id=trace_id,
        span_id=span_id,
        prompt_version="assistant_v1",
    )
    try:
        chain = LLMProviderChain(settings, transport=httpx.MockTransport(mock_response))
        result = asyncio.run(
            chain.generate(
                [ChatMessage(role="user", content=f"Contact {private_email}")],
                models={PROVIDER_GEMINI: "gemini-test"},
                prompt_version="assistant_v1",
                request_id=request_id,
            )
        )
        assert result.text == "safe response"
        line = json.loads(stream.getvalue().splitlines()[-1])
        assert LOG_FIELDS <= line.keys()
        assert line["trace_id"] == trace_id
        assert line["span_id"] == span_id
        assert line["request_id"] == request_id
        assert line["prompt_version"] == "assistant_v1"
        assert line["model_used"] == "gemini-test"
        assert line["fallback_used"] is False
        assert line["latency_ms"] >= 0
        assert key not in stream.getvalue()
        assert private_email not in stream.getvalue()

        try:
            raise ValueError(f"{private_email} {key}")
        except ValueError:
            logging.getLogger("observability-test").exception("safe_error_event")
        error_line = json.loads(stream.getvalue().splitlines()[-1])
        assert error_line["message"] == "safe_error_event"
        assert error_line["exception_type"] == "ValueError"
        assert "exc_info" not in error_line
        assert key not in stream.getvalue()
        assert private_email not in stream.getvalue()
    finally:
        clear_log_context()
        root.removeHandler(stream_handler)
        root.setLevel(previous_level)
        stream_handler.close()
