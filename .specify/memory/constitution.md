# DeskGuard Constitution

## Core Principles

### I. Scope Discipline & Simplicity (NON-NEGOTIABLE)
DeskGuard MUST remain a simple, maintainable, industry-grade capstone that covers
AI11-12 (Evaluated RAG & Tool-Using Agent) and FS11-12 (AI-Enabled Full-Stack
Application) without over-engineering.

- The system MUST support exactly 2 RBAC roles: `employee` and `it_agent`.
- The system MUST use exactly 4 SQLite tables: `users`, `tickets`,
  `assistant_approvals`, and `audit_logs`.
- The system MUST expose exactly 3 closure-bound FastMCP tools: `search_kb`,
  `get_ticket`, and `create_ticket`.
- The frontend MUST provide exactly 2 React views: Employee Portal and IT Admin
  Queue. Both views MUST reuse the same role-scoped `ChatPanel`.
- The project MUST NOT add PostgreSQL, pgvector, Redis, Celery, microservices,
  LangGraph, or unnecessary admin log tables.
- New capabilities MUST be rejected unless they are required to satisfy the
  capstone scope or a documented security/correctness defect.

**Rationale**: A constrained scope keeps the capstone auditable, testable, and
demonstrable while proving the required AI and full-stack competencies.

### II. Security, Privacy & Trust Boundaries (NON-NEGOTIABLE)
All access and data-handling paths MUST be fail-closed, least-privilege, and
safe against prompt-injection and secret leakage.

- Authentication MUST use Argon2id password hashing and JWT (PyJWT). RBAC
  dependencies MUST fail closed: unauthenticated requests return 401;
  unauthorized requests return 403.
- Secrets and API keys MUST NEVER be hardcoded or committed. Configuration MUST
  be loaded via `pydantic-settings` `SecretStr` from a gitignored `.env`; a
  sanitized `.env.example` MUST be maintained.
- FastMCP tool handlers MUST bind caller identity and DB session via server
  closures. The LLM MUST NEVER supply `user_id` or `role`.
- The model-path `create_ticket` flow MUST create a pending row in
  `assistant_approvals` with a single-use SHA-256 token hash (10-minute TTL)
  and return `approval_required`. Ticket creation MUST execute only after an
  atomic `pending -> used` confirmation. Replay or tamper attempts MUST return
  409.
- Ticket IDs MUST be validated against `^TKT-\d+$`. All DTOs MUST use strict
  Pydantic v2 validation with `extra="forbid"`.
- Emails and phone numbers MUST be masked as `[EMAIL]` and `[PHONE]`, and
  secrets MUST be masked as `[REDACTED]` before LLM calls and before logging.
- Untrusted text MUST be escaped and wrapped in `<untrusted_data>` XML
  delimiters before inclusion in prompts.

**Rationale**: The assistant handles access-request workflows; identity binding,
approval gating, and PII/secret controls are mandatory to prevent privilege
escalation and data exposure.

### III. Reliability & Provider Resilience
LLM-backed behavior MUST remain reliable under provider failures and MUST degrade
safely without corrupting user-facing state.

- LLM calls MUST use a 3-provider fallback chain in order: Groq (primary, fast
  model routing) -> OpenRouter (fallback 1) -> Gemini (fallback 2).
- Provider calls MUST use tenacity exponential backoff with jitter, MUST respect
  `Retry-After`, MUST enforce timeouts, MUST use a per-provider circuit
  breaker, and MUST enforce per-user rate limiting.
- If all providers fail, the system MUST return a graceful `degraded=true`
  fallback response; it MUST NOT fabricate tool side effects or ticket state.
- Prompts MUST be versioned under `backend/app/ai/prompts/`. Every trace/log
  record for an LLM interaction MUST include `prompt_version` and `model_used`.

**Rationale**: External model APIs are fallible; deterministic fallback and
traceable prompt/version metadata preserve availability and auditability.

### IV. Test-First Quality & Evaluation Gates (NON-NEGOTIABLE)
Behavioral correctness, security controls, and AI quality MUST be proven by
deterministic automated checks before changes are considered complete.

- Tests MUST be deterministic and offline by default, with zero network calls in
  unit tests and offline CI. The RAG/embedding path MUST provide a deterministic
  keyword/offline fallback.
- Backend tests MUST maintain >=80% branch coverage.
- The test suite MUST include negative RBAC tests (including 403 unauthorized
  cases), prompt-injection red-team tests, and approval replay/tamper coverage.
- Offline evaluation gates MUST pass in CI: >=85% RAG/agent accuracy and <=10%
  defended attack success rate (ASR).
- Playwright end-to-end tests MUST be configured with `channel: 'msedge'`.
- New behavior or bug fixes MUST add or update tests that fail before the fix
  and pass after it.

**Rationale**: The project is evaluated on both agent quality and secure
full-stack behavior; automated gates prevent regressions and unsupported claims.

### V. Observability, Traceability & Maintainable Delivery
The system MUST be observable in production-like runs and maintainable by a
small team.

- The backend MUST emit OpenTelemetry traces exported via OTLP to Jaeger.
- Logs MUST be structured JSON and MUST include `trace_id` and `span_id`.
- A thread-safe in-memory `DailyMetricsTracker` MUST be exposed at protected
  `GET /metrics/summary` (accessible to `it_agent` only; `employee` receives
  403).
- Code MUST follow a modular, clean architecture under
  `backend/app/{core,db,schemas,routers,services,ai,observability}` and
  `frontend/src/{api,components,pages,types}`.
- Changes MUST use small atomic conventional commits (`chore:`, `feat:`,
  `test:`, `docs:`) and MUST record AI usage honestly in `docs/AI_USAGE_LOG.md`.

**Rationale**: Traceable operations and disciplined delivery make AI behavior
debuggable, reviewable, and credible for capstone evaluation.

## Technology Stack & Architecture Constraints

- **Backend**: Python 3.12+, FastAPI, Uvicorn, SQLAlchemy 2.0, Alembic
  (`render_as_batch=True`), SQLite with `PRAGMA journal_mode=WAL` and
  `PRAGMA foreign_keys=ON`.
- **Package management**: Use `uv` only with `pyproject.toml` and `uv.lock`.
  Do not create or maintain a duplicate `requirements.txt`.
- **RAG & embeddings**: Use ChromaDB persisted locally with
  `gemini-embedding-001` (768-dim, cosine similarity clamped to 0.0-1.0) plus a
  deterministic keyword/offline fallback so unit tests and offline CI run with
  zero network calls. The corpus MUST live in `data/policy_docs/*.md`.
- **Citations**: Policy references MUST use the format `"Section X.Y"` (for
  example, `"vpn_access_policy.md, Section 3.2"`). The section symbol MUST NOT
  appear anywhere in code, prompts, docs, or UI.
- **Frontend**: React 19 + TypeScript + Vite, served via Nginx in Docker.
- **Deployment**: Docker Compose MUST define exactly 3 services: `api`, `web`,
  and `jaeger`, with multi-stage non-root Dockerfiles and a persistent volume
  for SQLite + ChromaDB. `GET /health` MUST run `SELECT 1` and return 200 OK on
  success or 503 on failure.
- **CI**: GitHub Actions MUST run ruff, bandit, pip-audit, pytest, offline eval
  gates, npm lint/build, and Docker build.
- **Windows execution**: On Windows, Python CLI tools MUST be invoked via
  `uv run python -m <module>` (including ruff, pytest, alembic, and uvicorn).

## Development Workflow & Quality Standards

- Work MUST be spec-first: define or update the relevant spec/plan/tasks before
  implementation changes that affect behavior.
- Keep changes small, reviewable, and atomic; prefer conventional commit types
  `chore:`, `feat:`, `test:`, and `docs:`.
- AI assistance MUST be logged honestly in `docs/AI_USAGE_LOG.md`, including
  what was generated, what was verified, and what was corrected.
- Code review and CI MUST verify constitution compliance, especially scope
  guardrails, RBAC, approval flow integrity, offline-test determinism, and
  secret/PII handling.
- Any deviation from a NON-NEGOTIABLE principle requires a documented amendment
  to this constitution before implementation proceeds.

## Governance

This constitution supersedes local conventions, templates, and ad-hoc practices
for DeskGuard. All specs, plans, tasks, reviews, and implementations MUST be
checked against it.

- **Amendments**: Proposed amendments MUST be made via a documented change to
  this file, include a Sync Impact Report, state the version bump rationale,
  and identify affected templates or operational docs. An amendment that weakens
  a NON-NEGOTIABLE principle MUST include explicit risk justification and a
  migration/mitigation plan.
- **Versioning policy**: Semantic versioning applies to governance.
  MAJOR: backward-incompatible principle removal or redefinition.
  MINOR: new principle/section or materially expanded guidance.
  PATCH: clarifications, wording, typo fixes, or non-semantic refinements.
- **Compliance review**: Every PR/review MUST confirm scope guardrails, RBAC
  fail-closed behavior, approval-token integrity, secret/PII controls, offline
  test/eval gates, and observability requirements. Complexity MUST be justified
  against Principle I; unjustified complexity MUST be rejected.
- **Runtime guidance**: Use `docs/AI_USAGE_LOG.md` for AI-use traceability and
  the project spec/plan/tasks artifacts for feature-level execution guidance.

**Version**: 1.0.0 | **Ratified**: 2026-12-17 | **Last Amended**: 2026-12-17
