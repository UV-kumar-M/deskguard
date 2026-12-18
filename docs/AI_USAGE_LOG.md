# AI Usage Log

## 2026-12-18 — Phase 4 offline evaluations and security gates

- Used Copilot assistance to add deterministic evaluation datasets and runner, API security
  and integration tests, and Microsoft Edge Playwright specifications.
- Corrected direct prompt-injection handling to refuse before tool planning and record only
  a content-free denial audit event. Corrected the evaluation database to use a temporary
  file-backed SQLite database after exercising FastMCP's worker-thread execution.
- Verified all 93 backend tests (87.24% branch coverage), Ruff, Bandit, offline evals (RAG
  100%, agent 100%, defended ASR 0%, 3.015 seconds), frontend lint/build, and Playwright
  test discovery.
- `pip_audit` ran but reported known vulnerabilities in installed `chromadb` and `orjson`;
  advisory data provided no fix versions. No package upgrade was attempted because no safe
  fixed version was identified.
- Playwright browser execution was not run against the already-listening local services to
  avoid modifying their database or invoking an environment whose offline/provider settings
  could not be verified. The suite is configured for Edge and its six tests were discovered.
- No `.env` files or credentials were read or modified; no database schema or domain-table
  changes were made.

## 2026-12-18 — Phase 5 observability, deployment, CI, and documentation

- Used Copilot assistance to add optional OTLP tracing, request/assistant/provider/tool log
  correlation fields, privacy-focused observability tests, Dockerfiles/Compose, CI, runbooks,
  threat and model cards, and the root README. Updated the documented cost estimates to match
  the referenced Groq and Gemini standard pricing; OpenRouter's free router remains explicitly
  variable-priced.
- Restricted client request IDs to opaque 32-hex tokens, templated request paths in telemetry,
  disabled plaintext Uvicorn access logs in documented commands, and removed exception
  messages/provider response excerpts from JSON logs to prevent PII/secret leakage. Updated
  the associated trace and Gemini security tests.
- Verified provider model availability/reference prices against current Groq, OpenRouter, and
  Gemini documentation on 2026-12-18. Confirmed the repository still has exactly three Compose
  services and did not add or alter database tables.
- Verified Ruff, Bandit, all 97 offline backend tests (87.19% branch coverage), offline evals
  (RAG 100%, agent 100%, defended ASR 0%), frontend lint/build, and `docker compose config`.
- The final eval run completed in 2.020 seconds; `docker compose config --services` confirmed
  only `jaeger`, `api`, and `web`.
- `uv run python -m pip_audit --skip-editable` reported nine known advisories in `chromadb
  1.5.9` and `orjson 3.13.0`, with no fix versions shown. CI preserves the full audit output
  and continues through remaining checks. This audit contacts its advisory service; provider
  tests/evaluations and OTLP export remain offline.
- Docker CLI and Compose are installed, but Docker Desktop's Linux daemon is not running, so
  image builds and `docker compose up --build` health validation could not run. No commit was
  created, per request. No `.env` file or credentials were read or modified.

## 2026-12-18 — `fixes` branch live-testing fixes, hardening, and documentation

- Investigated live-testing defects (greeting `"hi"` running `search_kb`, premature `create_ticket`
  proposals before clarification, role-blind `it_agent` replies, 240-char truncated KB context, raw
  ticket string splicing, `gpt-oss-20b` `max_tokens` truncation, and broken Markdown tables).
- Replaced unconditional pre-LLM RAG/planning in live mode with a bounded `tool_choice="auto"`
  loop, fixed Chroma cosine similarity math (`min(1.0, max(0.0, 1.0 - distance))`, `rag_min_score=0.55`),
  injected caller role context into the system prompt, passed full policy section text in
  `search_kb` `untrusted_data`, exposed non-PII requester display names in `get_ticket`, raised
  `llm_max_output_tokens=2048` with `groq_reasoning_effort="low"`, persisted ticket `policy_doc`/
  `policy_section`/`ai_summary`/`requester_email`, fixed `/api/chat` metrics double-counting,
  hardened `history` injection scanning and secret redaction, and removed blind SSE retry.
- Completed capstone documentation gaps in `README.md` (architecture & LLMOps diagram, AI-vs-human
  contribution, known limitations), `docs/RUNBOOK.md` (alert thresholds, prompt/model rollback),
  `docs/MODEL_PROMPT_CARDS.md`, and `specs/001-deskguard-ai-helpdesk/tasks.md` (`T073`).
- Verified Ruff, Bandit (`0` issues), full `pytest` (`87.67%` branch coverage), offline evals
  (`11/11` RAG, `7/7` agent, `7/7` attacks defended, `1.520s`), and frontend lint/build; Docker
  Compose and Playwright Edge E2E (`6/6`) were verified during live testing. No `.env` credentials
  were read or committed.
