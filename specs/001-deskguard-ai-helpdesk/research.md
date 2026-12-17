# Phase 0 Research: DeskGuard AI Helpdesk & Access Assistant

**Date**: 2026-04-16  
**Branch**: `001-deskguard-ai-helpdesk`  
**Spec**: [spec.md](./spec.md) | **Plan**: [plan.md](./plan.md)

All technical context items are resolved by the constitution and user planning input. No
`NEEDS CLARIFICATION` items remain.

## Decisions

### 1. Backend runtime and package management
- **Decision**: Python 3.12+, FastAPI + Uvicorn, managed with `uv` only (`pyproject.toml` + `uv.lock`).
- **Rationale**: Matches constitution; `uv` gives fast reproducible installs and a single lockfile.
- **Alternatives considered**: pip + requirements.txt (rejected: duplicates dependency source; forbidden). Poetry (rejected: not requested; adds tooling variance).

### 2. Data storage
- **Decision**: SQLite via SQLAlchemy 2.0 with `PRAGMA journal_mode=WAL` and `PRAGMA foreign_keys=ON`; Alembic migrations with `render_as_batch=True`.
- **Rationale**: Constitution-mandated; WAL supports local concurrent reads; batch mode is required for SQLite ALTER TABLE compatibility.
- **Alternatives considered**: PostgreSQL/pgvector (rejected: forbidden over-engineering). Raw sqlite3 (rejected: loses ORM/migration consistency).

### 3. Schema scope
- **Decision**: Exactly 4 tables: `users`, `tickets`, `assistant_approvals`, `audit_logs`.
- **Rationale**: Constitution hard limit. `audit_logs` covers security/workflow traceability without adding admin-log tables.
- **Alternatives considered**: Separate `sessions`, `metrics`, `tool_calls` tables (rejected: exceeds 4-table limit; metrics are in-memory).

### 4. Auth and RBAC
- **Decision**: Argon2id password hashes + JWT (PyJWT). RBAC via FastAPI dependencies (`get_current_user`, `require_role`). 401 for missing/invalid/expired auth; 403 for role denial; 404 for non-disclosing cross-user ticket access.
- **Rationale**: Constitution-mandated fail-closed behavior and standard capstone pattern.
- **Alternatives considered**: Session cookies (rejected: less aligned with explicit API/JWT requirement). Role checks in handlers only (rejected: easy to miss; dependency is safer).

### 5. MCP tool design
- **Decision**: Exactly 3 FastMCP tools (`search_kb`, `get_ticket`, `create_ticket`) created per-request/per-session with closure-bound `current_user` and DB session. Tool schemas expose no `user_id`/`role`.
- **Rationale**: Prevents model-supplied identity escalation; satisfies constitution.
- **Alternatives considered**: Global tool registry with user args (rejected: privilege-escalation risk). More tools (rejected: exceeds limit).

### 6. Approval-gated ticket creation
- **Decision**: `create_ticket` tool writes `assistant_approvals` row (`status=pending`, `expires_at=now+10m`, `payload_hash`, `token_hash=sha256(raw_token)`) and returns `approval_required` + opaque token. `POST /api/chat/approve` accepts `decision` (`approve`/`cancel`). Approve atomically verifies ownership/hash/expiry/payload/status and transitions `pending -> used` then creates ticket `PENDING_APPROVAL`. Cancel transitions `pending -> cancelled`. Conflicts return 409.
- **Rationale**: Single-use token hash prevents replay/tamper; atomic transaction prevents double-create; cancel avoids orphan pending rows.
- **Alternatives considered**: Create ticket then approve (rejected: side effect before confirmation). Store raw token (rejected: weaker leak posture). Auto-expire by background job only (rejected: unnecessary complexity; expiry checked on confirm).

### 7. Manual ticket fallback
- **Decision**: Add `POST /api/tickets` for authenticated employees (manual form: title, description, category, priority). Server sets requester from JWT and status `PENDING_APPROVAL`. IT agents may also create if needed, but UI exposes button on Employee Portal.
- **Rationale**: Demo resilience when LLMs are degraded; keeps workflow moving without bypassing admin review.
- **Alternatives considered**: LLM-only ticket creation (rejected: poor degraded-mode UX). Admin-only manual creation (rejected: doesn't help employee).

### 8. RAG and citations
- **Decision**: ChromaDB persistent local collection, embeddings via `gemini-embedding-001` (768-dim), cosine similarity clamped to [0,1]. Chunk by markdown section headings; store metadata `{doc, section, title, content_hash}`. Retrieval returns `{doc, section, snippet, score}` and citation string `"Section X.Y"`. Deterministic keyword/offline fallback scores by normalized token overlap/TF when embeddings unavailable or in offline/test mode.
- **Rationale**: Meets AI11-12 RAG requirement while keeping offline CI deterministic and zero-network.
- **Alternatives considered**: Always-online embeddings (rejected: breaks offline tests). Vector DB server (rejected: over-engineering).

### 9. Prompt injection and PII controls
- **Decision**: Guardrails pipeline: validate/normalize input -> mask emails/phones/secrets -> escape XML delimiters and wrap untrusted content in `<untrusted_data>` -> pass tool allow-list and bounded max_steps=6. Same treatment for retrieved ticket descriptions.
- **Rationale**: Defense in depth; stored ticket content is an injection vector (seed includes fixture).
- **Alternatives considered**: Prompt-only instruction (rejected: insufficient). Block all special chars (rejected: breaks legitimate input).

### 10. LLM provider fallback
- **Decision**: Provider interface with adapters for Groq (primary), OpenRouter (fallback 1), Gemini (fallback 2). `tenacity` retry with exponential backoff+jitter on transient errors; respect `Retry-After`. Per-provider circuit breaker (closed/open/half-open). Per-user request rate limit returns 429 + Retry-After. Router picks cheap-vs-strong model by task class. All failures => `degraded=true` safe response.
- **Rationale**: Constitution-mandated reliability and cost-aware routing.
- **Alternatives considered**: Single provider (rejected: fragile). Background queue retries (rejected: Celery/queue forbidden).

### 11. Observability
- **Decision**: OpenTelemetry SDK with OTLP HTTP exporter to Jaeger; safe no-op when `OTEL_EXPORTER_OTLP_ENDPOINT` unset. JSON logs include `trace_id`, `span_id`, `request_id`, `prompt_version`, `model_used`, `fallback_used`, `latency_ms`. `DailyMetricsTracker` is thread-safe in-memory (requests/errors/latency/p95/tokens/estimated USD cost/fallback_count/provider_counts), exposed at `GET /metrics/summary` for `it_agent`.
- **Rationale**: Required by constitution and spec; in-memory tracker fits single-node demo.
- **Alternatives considered**: Prometheus/DB metrics (rejected: extra infra/table pressure).

### 12. Frontend architecture
- **Decision**: React 19 + TypeScript + Vite. Routes: `/login`, `/employee`, `/admin`. Shared `ChatPanel` used by both portals; role-aware behavior via current user context. Typed API client attaches JWT, parses RFC 9457 errors, clears token and redirects on 401. SSE via `fetch` streaming reader with non-streaming JSON fallback.
- **Rationale**: Minimal, testable, matches constitution and UX constraints.
- **Alternatives considered**: Next.js (rejected: heavier than needed). WebSocket chat (rejected: SSE sufficient). Separate chat components per role (rejected: violates shared-ChatPanel rule).

### 13. UI style and accessibility
- **Decision**: Neutral off-white/slate palette, 1px borders, single restrained indigo/slate accent, Inter/system-ui, monospace for ticket codes/citations, visible focus rings, semantic HTML, loading/empty/error states, inline error banners. No gradients/glassmorphism/bouncy animation.
- **Rationale**: User-requested senior-engineer minimalist aesthetic and accessibility.
- **Alternatives considered**: Component library-heavy theme (rejected: risks generic look and bloat).

### 14. Deployment and CI
- **Decision**: Docker Compose with `api`, `web`, `jaeger`; multi-stage non-root Dockerfiles; persistent volume mounted at `/app/data` for SQLite + ChromaDB. GitHub Actions CI runs ruff, bandit, pip-audit, pytest + eval gate, npm lint/build, Docker build.
- **Rationale**: Constitution-mandated; reproducible demo.
- **Alternatives considered**: Kubernetes (rejected: over-engineering).

### 15. Testing strategy
- **Decision**: Offline pytest with in-memory SQLite and mocked provider HTTP transport. Security tests cover RBAC 403, cross-user 404, approval replay/expiry/tamper/cross-user/cancel conflicts, prompt injection, PII/secret masking, malformed ticket IDs. Evals are deterministic dataset runners with non-zero exit on threshold failure. Playwright E2E uses `channel: 'msedge'`.
- **Rationale**: Meets constitution gates and makes CI reliable.
- **Alternatives considered**: Live provider integration tests in CI (rejected: flaky/non-deterministic/costly).
