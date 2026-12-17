# Implementation Plan: DeskGuard AI Helpdesk & Access Assistant

**Branch**: `001-deskguard-ai-helpdesk` | **Date**: 2026-04-16 | **Spec**: [spec.md](./spec.md)
**Input**: Feature specification from `specs/001-deskguard-ai-helpdesk/spec.md` and user planning constraints.

## Summary

Build DeskGuard as a minimal, modular full-stack capstone: a FastAPI + SQLite backend with a
closure-bound FastMCP agent (3 tools), policy-grounded RAG over 4 local Markdown docs, and a
React 19 + TypeScript frontend with 2 role-scoped workspaces sharing one `ChatPanel`. The core
safety property is approval-gated ticket creation: the agent proposes access requests, but tickets
are created only after explicit user confirmation using a single-use SHA-256 token hash with a
10-minute TTL and atomic `pending -> used` execution. Reliability is handled by a Groq ->
OpenRouter -> Gemini fallback chain with backoff/circuit breaker/rate limiting and a safe
`degraded=true` response. All tests/evals run offline with deterministic fallbacks and mocked
providers.

## Technical Context

**Language/Version**: Python 3.12+ (backend), TypeScript 5.x + React 19 (frontend)  
**Primary Dependencies**: FastAPI, Uvicorn, SQLAlchemy 2.0, Alembic (`render_as_batch=True`),
PyJWT, Argon2id (`argon2-cffi`/`pwdlib` per chosen lib), `pydantic-settings`, tenacity, FastMCP,
ChromaDB, OpenTelemetry SDK + OTLP exporter, httpx (provider HTTP client); Vite, React Router,
Playwright (`channel: 'msedge'`)  
**Storage**: SQLite (WAL + FK ON) for `users`, `tickets`, `assistant_approvals`, `audit_logs`;
ChromaDB persisted locally under `/app/data/chromadb` (or `backend/data/chromadb` locally);
Markdown policy corpus in `data/policy_docs/*.md`  
**Testing**: `uv run python -m pytest` (unit/integration/security, offline, in-memory SQLite,
mocked HTTP transport, `--cov=app --cov-branch --cov-fail-under=80`), `uv run python -m ruff check .`,
`uv run python -m bandit -r app`, `uv run python -m pip_audit`, `uv run python -m evals.run_evals`; frontend `npm run lint`,
`npm run build`; Playwright E2E (`channel: 'msedge'`); offline eval runner in `evals/`  
**Target Platform**: Local Windows dev (uv + Node), Linux containers via Docker Compose (3 services:
`api`, `web`, `jaeger`)  
**Project Type**: Web application (`backend/` + `frontend/`)  
**Performance Goals**: Offline pytest + eval suite < 30s with zero external network calls; health
check responds within normal local timeout; p95/avg latency recorded per request in metrics  
**Constraints**: Exactly 2 roles; 4 tables; 3 MCP tools; 2 React views (+ login). No PostgreSQL,
pgvector, Redis, Celery, microservices, LangGraph, or extra admin-log tables. No secrets in repo.
No network calls in unit tests/offline CI. Citation format `"Section X.Y"` only.  
**Scale/Scope**: Capstone demo scale (3 seeded users, 8 seeded tickets, 4 policy docs, single-node
SQLite). Designed for clarity, auditability, and deterministic evaluation rather than horizontal
scale.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Gate | Status | Evidence |
|------|--------|----------|
| I. Scope discipline (2 roles, 4 tables, 3 MCP tools, 2 views, no forbidden infra) | PASS | Roles: `employee`, `it_agent`. Tables: `users`, `tickets`, `assistant_approvals`, `audit_logs`. MCP tools: `search_kb`, `get_ticket`, `create_ticket`. Views: Employee Portal, IT Admin Queue + minimal Login screen; shared `ChatPanel`. No forbidden tech. |
| II. Security/privacy/trust boundaries | PASS | JWT + Argon2id; fail-closed 401/403; non-disclosing 404 for cross-user ticket access. Secrets via `pydantic-settings` `SecretStr` + `.env.example`. MCP closures bind identity/session (no LLM-supplied user_id/role). Approval gate: pending row, SHA-256 token hash, 10-min TTL, payload hash, atomic `pending -> used`, 409 on replay/tamper/expiry/cross-user/cancelled-invalid. `^TKT-\d+$`, strict Pydantic v2 `extra="forbid"`. PII/secret masking before LLM/logs. `<untrusted_data>` escaping/spotlighting. |
| III. Reliability & provider resilience | PASS | Groq -> OpenRouter -> Gemini; tenacity backoff+jitter; respect Retry-After; timeouts; per-provider circuit breaker; per-user rate limit (429 + Retry-After); safe `degraded=true` fallback with no fabricated side effects. Prompts versioned under `backend/app/ai/prompts/`; `prompt_version` + `model_used` logged/traced. |
| IV. Test-first quality & eval gates | PASS | Offline deterministic tests (in-memory SQLite, mocked HTTP transport, keyword RAG fallback). >=80% branch coverage. Negative RBAC 403 tests, prompt-injection red-team tests, approval replay/tamper tests. Offline eval gates: >=85% RAG/agent accuracy, <=10% defended ASR. Playwright `channel: 'msedge'`. |
| V. Observability/traceability/maintainable delivery | PASS | OTel traces via OTLP to Jaeger (safe no-op when unset). Structured JSON logs with `trace_id`, `span_id` (+ request_id, prompt/model/latency). Thread-safe in-memory `DailyMetricsTracker` at protected `GET /metrics/summary` (it_agent only). Modular layout as specified. Conventional commits; `docs/AI_USAGE_LOG.md`. |
| Tech stack constraints | PASS | Python 3.12+, FastAPI, Uvicorn, SQLAlchemy 2.0, Alembic `render_as_batch=True`, SQLite WAL+FK ON. uv only (`pyproject.toml` + `uv.lock`). ChromaDB local + `gemini-embedding-001` (768-dim cosine clamped 0-1) + deterministic keyword/offline fallback. React 19+TS+Vite+Nginx. 3-service Docker Compose. `/health` runs `SELECT 1`. CI includes ruff, bandit, pip-audit, pytest, offline eval gates, npm lint/build, Docker build. Windows CLI via `uv run python -m ...`. |

**Gate result (pre-research): PASS — no violations.**

**Post-design re-check (Phase 1): PASS — no violations.** Design artifacts preserve all
constitution constraints: 4 tables, 3 MCP tools, 2 views + login, strict approval gate and RBAC,
offline-first testing/evals, in-memory metrics, no forbidden infrastructure.

**Post-design alignment (resolved in spec FR-019, FR-046..FR-050):**
- Seed tickets are `TKT-101..TKT-108`; fixtures include cross-user, prompt-injection, and
  out-of-scope cases while preserving all original `TKT-101..TKT-105` coverage.
- `POST /api/tickets` manual fallback, `decision: "cancel"`, and `VITE_SHOW_DEMO_HINTS` gating are
  explicit spec requirements; all are role-scoped and audited where applicable.
- `GET /api/tickets?status=&q=` uses newest-first ordering with clear empty states.
- Canonical ticket categories are `vpn`, `software`, `password`, `security`, `general`;
  canonical statuses are `PENDING_APPROVAL`, `APPROVED`, `REJECTED` with display labels
  Pending Approval / Approved / Rejected.

## Project Structure

### Documentation (this feature)

```text
specs/001-deskguard-ai-helpdesk/
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/
│   └── openapi.md
├── checklists/
│   └── requirements.md
└── tasks.md             # generated by /speckit.tasks
```

### Source Code (repository root)

```text
backend/
├── pyproject.toml
├── uv.lock
├── Dockerfile
├── alembic.ini
├── alembic/
│   ├── env.py                  # render_as_batch=True for SQLite
│   ├── script.py.mako
│   └── versions/
├── app/
│   ├── __init__.py
│   ├── main.py                 # FastAPI app, lifespan, CORS (dev), /health
│   ├── core/
│   │   ├── config.py           # pydantic-settings, SecretStr, env flags
│   │   ├── security.py         # Argon2id hash/verify, JWT encode/decode
│   │   ├── rbac.py             # get_current_user, require_role dependencies
│   │   ├── errors.py           # RFC 9457 Problem Details handlers
│   │   └── rate_limit.py       # per-user in-memory limiter (429 + Retry-After)
│   ├── db/
│   │   ├── session.py          # engine, SessionLocal, WAL+FK pragmas
│   │   ├── models.py           # User, Ticket, AssistantApproval, AuditLog
│   │   └── seed.py             # idempotent seed + --reset (guarded)
│   ├── schemas/
│   │   ├── auth.py
│   │   ├── tickets.py          # strict DTOs, ^TKT-\d+$, enums
│   │   ├── chat.py
│   │   └── common.py           # ProblemDetails, pagination/filter params
│   ├── routers/
│   │   ├── auth.py             # POST /api/auth/login, GET /api/auth/me
│   │   ├── tickets.py          # GET/POST /api/tickets, GET /api/tickets/{ticket_code}
│   │   ├── chat.py             # POST /api/chat (SSE/JSON), POST /api/chat/approve
│   │   ├── admin.py            # POST /api/admin/tickets/{ticket_code}/decision
│   │   └── metrics.py          # GET /metrics/summary (it_agent only)
│   ├── services/
│   │   ├── ticket_service.py   # CRUD, filters, RBAC-scoped queries
│   │   └── approval_service.py # create/confirm/cancel, SHA-256 hash, atomic gate
│   ├── ai/
│   │   ├── prompts/
│   │   │   └── assistant_v1.md
│   │   ├── providers.py        # Groq/OpenRouter/Gemini adapters + fallback
│   │   ├── router.py           # cheap-vs-strong routing + cost estimate
│   │   ├── guardrails.py       # PII/secret mask, XML escape, injection defense
│   │   ├── agent.py            # bounded loop (max_steps=6), tool dispatch
│   │   ├── rag/
│   │   │   ├── ingest.py       # chunk, hash, sync to ChromaDB
│   │   │   └── retriever.py    # embedding + keyword fallback, Section X.Y cites
│   │   └── mcp/
│   │       └── server.py       # closure-bound search_kb/get_ticket/create_ticket
│   └── observability/
│       ├── otel.py             # OTLP export to Jaeger, safe no-op
│       ├── logging.py          # JSON logs w/ trace/span/request IDs
│       └── metrics.py          # DailyMetricsTracker (thread-safe)
└── tests/
    ├── conftest.py             # in-memory SQLite, test client, fake providers
    ├── unit/
    ├── integration/
    └── security/

evals/
├── __init__.py                 # enables `uv run python -m evals.run_evals`
├── datasets/
│   ├── rag.json
│   ├── agent.json
│   └── attacks.json
└── run_evals.py                # offline runner, non-zero exit on gate failure

frontend/
├── package.json
├── package-lock.json
├── Dockerfile
├── nginx.conf                  # serves SPA + /api proxy to api:8000
├── vite.config.ts              # /api proxy for local dev
├── index.html
├── src/
│   ├── main.tsx
│   ├── App.tsx
│   ├── api/
│   │   ├── client.ts           # typed fetch, JWT attach, 401 redirect, RFC9457 parse
│   │   ├── auth.ts
│   │   ├── tickets.ts
│   │   └── chat.ts
│   ├── components/
│   │   ├── ChatPanel.tsx       # shared role-scoped chat (SSE + fallback)
│   │   ├── ManualTicketModal.tsx
│   │   ├── TicketBadge.tsx
│   │   ├── ConfirmCard.tsx
│   │   └── ErrorBanner.tsx
│   ├── pages/
│   │   ├── LoginPage.tsx
│   │   ├── EmployeePage.tsx
│   │   └── AdminPage.tsx
│   ├── types/
│   │   └── index.ts
│   └── styles/
│       └── app.css             # restrained slate/indigo system, 1px borders
└── tests/
    └── e2e/
        └── *.spec.ts           # Playwright, channel: 'msedge'

data/
└── policy_docs/
    ├── vpn_access_policy.md
    ├── software_request_sop.md
    ├── password_reset_sop.md
    └── security_guidelines.md

docker-compose.yml              # api, web, jaeger + persistent /app/data volume
.env.example
.github/
└── workflows/
    └── ci.yml
docs/
├── THREATS.md
├── RUNBOOK.md
├── MODEL_PROMPT_CARDS.md
└── AI_USAGE_LOG.md
README.md
```

**Structure Decision**: Web application (`backend/` + `frontend/`) with root-level `evals/`,
`data/policy_docs/`, `docs/`, and Docker/CI files. This matches constitution-mandated module
layout and keeps the capstone auditable as a single repository.

## Key Design Decisions

1. **Manual fallback ticket creation**: `POST /api/tickets` allows authenticated employees to
   create a ticket directly (title, description, category, priority) when LLM providers are
   degraded. Server sets requester from JWT, status `PENDING_APPROVAL`, and records an audit log.
   This does not bypass admin decision flow.
2. **Explicit cancel**: `POST /api/chat/approve` accepts `decision: "approve" | "cancel"`.
   Cancel atomically marks a pending approval `cancelled` (no ticket created). Invalid/expired/
   replay/cross-user/tampered requests still return 409.
3. **Ticket filtering/search**: `GET /api/tickets` supports `status`, `q` (simple SQL LIKE over
   ticket code/title/category/requester email for admins; scoped to own tickets for employees),
   ordered newest first. UI shows clean empty states.
4. **Dev/demo login hints**: Login page renders quick-fill role buttons (Alice/Bob/Admin) only
   when `VITE_SHOW_DEMO_HINTS=true`; off by default in production configs.
5. **Relative API routing**: Frontend uses `/api/...` only. Vite dev proxy forwards `/api` to
   backend; Nginx proxies `/api` to `api:8000` in Docker. No CORS mismatch in default flows.
6. **Citation contract**: RAG results return structured `{doc, section, snippet, score}` and
   rendered citation text `"Section X.Y"` (never section symbol).
7. **Idempotent startup/reset**: Lifespan runs Alembic migrations, idempotent seed, and
   content-hash Chroma sync. Metadata-create is restricted to isolated test fixtures, not app
   startup. `uv run python -m app.db.seed --reset` resets demo data; guarded by environment check
   to prevent accidental production use.
8. **Logout/expired-token handling**: Frontend API client clears JWT and redirects to `/login` on
   any 401 (except login endpoint failure shown inline).
9. **Approval token storage**: Store only SHA-256 hash of the one-time token; return raw token to
   client once. Confirmation compares hash + user + expiry + payload hash + status in one atomic
   transaction.
10. **Offline-first AI path**: No API keys => provider adapters disabled; retriever uses
    deterministic keyword scoring fallback; agent returns grounded keyword answer or
    `degraded=true` safe response as applicable. Evals/tests force offline mode.
11. **Observability staging**: Phase 1 establishes JSON logging and no-op tracing/context hooks
    with request/trace/span IDs. Phase 2/3 emit the existing fields from LLM/UI paths. Phase 5
    only configures the OTLP/Jaeger exporter and extends log schema with prompt/model/fallback/
    latency metadata. No new observability framework is introduced.

## Spec Alignment Notes

- FR-019 now defines seed tickets `TKT-101` through `TKT-108`; no unresolved plan/spec delta
  remains for seed scope.
- FR-015/US3 requires confirm-before-create; FR-047 and US3 acceptance scenario 5 now define
  explicit `cancel` behavior. Cancel creates no ticket and remains compatible with the
  "no side effect without confirmation" rule.
- FR-048 defines manual `POST /api/tickets` as a role-scoped, audited fallback path. It results in
  `PENDING_APPROVAL`, does not use MCP/LLM tools, and does not bypass admin review.
- FR-049 gates demo quick-fill hints behind `VITE_SHOW_DEMO_HINTS=true`.
- FR-046 captures the exact RFC 9457 status-code contract referenced below.

## HTTP Status Code Contract (RFC 9457)

All non-2xx responses MUST use `application/problem+json` Problem Details (RFC 9457). This is
tracked as FR-046. The exact status-code contract is:

| Status | Meaning / Trigger |
|--------|-------------------|
| `400` | Malformed JSON or invalid query filter |
| `401` | Missing, invalid, or expired JWT |
| `403` | Wrong role (employee calling `/api/admin/*` or `/metrics/summary`) |
| `404` | Ticket missing or cross-user employee read (non-disclosing) |
| `409` | Replayed/expired/tampered/cross-user approval token, or re-deciding a closed ticket |
| `422` | Pydantic validation errors (empty/oversized >2000 char chat, bad `^TKT-\d+$` ID, extra fields, invalid enum) |
| `429` | Per-user rate limit exceeded (with `Retry-After` header) |
| `503` | `GET /health` when SQLite `SELECT 1` fails |

Problem Details fields: `type`, `title`, `status`, `detail`, `instance`, plus optional `code`,
`errors`, and `retry_after_seconds`. This contract is mirrored in
[`contracts/openapi.md`](./contracts/openapi.md) and MUST be enforced by centralized FastAPI
exception handlers.

## Complexity Tracking

No constitution violations requiring justification.
