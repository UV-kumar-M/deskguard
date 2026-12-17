# Tasks: DeskGuard AI Helpdesk & Access Assistant

**Input**: Design documents from `specs/001-deskguard-ai-helpdesk/`
**Prerequisites**: `plan.md` (required), `spec.md` (required for user stories), `research.md`,
`data-model.md`, `contracts/openapi.md`

**Tests**: Included because the spec explicitly requires offline pytest, evals, and E2E gates.
Write tests first (red) before implementation; all test tasks are offline by default.

**Organization**: Tasks are grouped by delivery phase, then mapped to user stories (US1-US6) where
applicable, per the requested phase order: Backend Core -> AI/RAG/MCP/Fallback -> Frontend ->
Evals/Security/E2E -> Jaeger/Docker/CI/Docs.

## Format: `[ID] [P?] [Story?] Description`

- **[P]**: Can run in parallel (different files, no dependencies).
- **[Story]**: User story traceability (US1-US6).
- Exact file paths are included.

---

## Phase 1: Backend Core (Setup + Foundational + US1/US4 REST core)

**Purpose**: Project scaffolding, configuration, database, auth/RBAC, error contract, seeded data,
ticket/approval core services, and API routes without LLM dependency. Completes auth/admin ticket
workflows end-to-end.

**Checkpoint**: Backend runs offline; auth/login/me, ticket CRUD/filtering, decisions, approval
confirm/cancel, metrics, health, and RFC 9457 errors work; tests pass before Phase 2.

- [X] T001 [P] Create feature structure per plan: `backend/app/{core,db,schemas,routers,services,ai,observability}/`, `backend/tests/{unit,integration,security}/`, `evals/datasets/`, `frontend/src/{api,components,pages,types}/`, `frontend/tests/e2e/`, `docs/`; add `backend/app/__init__.py` and `evals/__init__.py` for module invocation.
- [X] T002 Initialize backend with `uv`: create `backend/pyproject.toml` (Python 3.12+, FastAPI, Uvicorn, SQLAlchemy 2.0, Alembic, PyJWT, Argon2id, pydantic-settings, tenacity, FastMCP, ChromaDB, httpx, OpenTelemetry SDK/OTLP, pytest, pytest-cov, ruff, bandit, pip-audit) and generate `backend/uv.lock` via `uv lock`. Do NOT create `requirements.txt`.
- [X] T003 [P] Add `backend/alembic.ini` and `backend/alembic/env.py` configured with `render_as_batch=True` for SQLite migrations.
- [X] T004 [P] Implement `backend/app/core/config.py` with pydantic-settings `SecretStr`, `.env` loading, `SEED_DEMO_PASSWORD`, provider keys, OTLP endpoint, rate-limit config, `VITE_SHOW_DEMO_HINTS` passthrough docs, and offline flag.
- [X] T005 [P] Implement `backend/app/db/session.py`: SQLAlchemy engine/session, SQLite `PRAGMA journal_mode=WAL`, `PRAGMA foreign_keys=ON`, dependency `get_db`.
- [X] T006 Implement `backend/app/db/models.py`: exactly 4 ORM models (`User`, `Ticket`, `AssistantApproval`, `AuditLog`) with fields/enums/FKs from `data-model.md`; generate initial Alembic migration under `backend/alembic/versions/`.
- [X] T007 [P] Implement `backend/app/core/security.py`: Argon2id password hash/verify and JWT encode/decode with expiry; JWT subject uses user id.
- [X] T008 [P] Implement `backend/app/core/rbac.py`: `get_current_user`, `require_roles` dependencies; re-read user role from DB; 401 for missing/invalid/expired JWT; 403 for wrong role.
- [X] T009 [P] [FR-046] Implement `backend/app/core/errors.py`: RFC 9457 `application/problem+json` handlers for exact contract (400 malformed JSON/invalid query, 401, 403, 404 non-disclosing, 409, 422 Pydantic, 429 with `Retry-After`, 503 health).
- [X] T010 [P] Implement `backend/app/core/rate_limit.py`: thread-safe per-user limiter returning 429 + `Retry-After` header.
- [ ] T011 [P] [FR-020/FR-050] Implement strict Pydantic v2 DTOs with `extra="forbid"`: `backend/app/schemas/auth.py`, `backend/app/schemas/tickets.py` (`TicketCode` pattern `^TKT-\d+$`; categories `vpn|software|password|security|general`; statuses `PENDING_APPROVAL|APPROVED|REJECTED`; manual ticket DTO; decision DTO), `backend/app/schemas/chat.py`, `backend/app/schemas/common.py` (ProblemDetails, query filters). [partial: auth.py + common.py done; tickets/chat deferred]
- [X] T012 [FR-006/FR-019/FR-050] Implement `backend/app/db/seed.py`: idempotent seed for 3 users and tickets `TKT-101..TKT-108`, including cross-user `TKT-102`, injection fixture `TKT-107`, and out-of-scope fixture `TKT-108`; `uv run python -m app.db.seed --reset` guarded against production.
- [ ] T013 [P] [US1] Implement `backend/app/services/ticket_service.py`: scoped list/get/create, `status`/`q` filtering, newest-first, non-disclosing 404, admin decision with state transition conflict.
- [ ] T014 [P] [US3/FR-047] Implement `backend/app/services/approval_service.py`: create pending approval (SHA-256 token hash, payload hash, 10-min TTL), atomic approve (`pending -> used` + ticket create), explicit `decision: "approve" | "cancel"` with cancel -> `cancelled`, 409 on replay/expiry/tamper/cross-user/invalid state.
- [X] T015 [P] [US1] Implement `backend/app/routers/auth.py`: `POST /api/auth/login`, `GET /api/auth/me`.
- [ ] T016 [P] [US1/US4] Implement `backend/app/routers/tickets.py`: `GET /api/tickets` (filters), `POST /api/tickets` (manual fallback), `GET /api/tickets/{ticket_code}`.
- [ ] T017 [P] [US3] Implement `backend/app/routers/chat.py` REST shell for `POST /api/chat`, `POST /api/chat/approve` wired to approval service (AI agent integrated in Phase 2); enforce input guardrails hook points and rate limiting.
- [ ] T018 [P] [US4] Implement `backend/app/routers/admin.py`: `POST /api/admin/tickets/{ticket_code}/decision` (it_agent only).
- [ ] T019 [P] [US5] Implement `backend/app/observability/metrics.py`: thread-safe in-memory `DailyMetricsTracker` with requests/errors/avg/p95/tokens/estimated USD cost/fallback_count/provider_counts; `backend/app/routers/metrics.py` `GET /metrics/summary` (it_agent only, 403 employee).
- [X] T020a [P] [US5] [FR-033] Establish minimal observability foundation in `backend/app/observability/logging.py` and `backend/app/observability/otel.py`: JSON formatter, request/trace/span context helpers, no-op tracer provider when OTLP is unset. Do not configure Jaeger export here.
- [ ] T020 Implement `backend/app/main.py`: FastAPI app, lifespan (Alembic upgrade only; metadata-create restricted to test fixtures; idempotent seed; Chroma sync hook in Phase 2), exception handlers, request middleware that attaches `request_id`/`trace_id`/`span_id` using T020a, `GET /health` running `SELECT 1` -> 200/503. [partial: middleware/exception handlers/auth router/health done; lifespan/seed/Chroma hook deferred]
- [X] T021 [P] [US1/US4/FR-046] Write tests first in `backend/tests/integration/test_auth_rbac.py`: login/me, 401 missing/invalid/expired JWT, 403 employee on admin/metrics, cross-user 404, Problem Details shape/status codes.
- [ ] T022 [P] [US1/US4/US3/FR-046/FR-047/FR-048] Write tests first in `backend/tests/integration/test_tickets_approvals.py`: ticket CRUD/filters/newest-first/empty state, manual create, validation 422s, invalid state 409, approval replay/expiry/tamper/cross-user/cancel conflicts.
- [ ] T023 [P] Run `uv run python -m pytest --cov=app --cov-branch --cov-fail-under=80` for Phase 1 tests; fix failures before Phase 2; commit `feat: backend core auth tickets approvals and problem details`.

---

## Phase 2: AI / RAG / MCP / Fallback (US2/US3/US5)

**Purpose**: Policy-grounded RAG, guardrails, bounded agent with 3 closure-bound MCP tools,
multi-provider fallback with circuit breaker/rate limits, prompt versioning, and chat SSE/JSON.

**Checkpoint**: Offline chat answers cite `Section X.Y`, out-of-scope refusals work, approval-gated
tool path works with zero network, provider chaos tests pass; commit `feat: offline-first rag agent and provider fallback`.

- [ ] T024 [P] [US2] Implement `backend/app/ai/rag/ingest.py`: parse `data/policy_docs/*.md` by `Section X.Y` headings, content-hash, Chroma sync idempotent, metadata `{doc, section, snippet, content_hash}`.
- [ ] T025 [P] [US2] Implement `backend/app/ai/rag/retriever.py`: Chroma retrieval with `gemini-embedding-001` (768-dim cosine clamped 0.0-1.0) plus deterministic keyword/offline fallback; returns structured `{doc, section, snippet, score}` and `"Section X.Y"` citations.
- [ ] T026 [P] [US2/US3] Implement `backend/app/ai/guardrails.py`: mask emails/phones/secrets (`[EMAIL]`, `[PHONE]`, `[REDACTED]`), escape XML/`</untrusted_data>` breakouts, wrap untrusted data, validate ticket ID pattern, detect injection patterns for logging/eval.
- [ ] T027 [P] [US5] Implement `backend/app/ai/providers.py`: Groq -> OpenRouter -> Gemini adapters with httpx mocked transport in tests, tenacity exponential backoff+jitter respecting `Retry-After`, strict timeouts, per-provider circuit breaker, fallback chain, all-fail `degraded=true`.
- [ ] T028 [P] [US5] Implement `backend/app/ai/router.py`: cheap-vs-strong model routing, token accounting, estimated USD cost, `prompt_version`/`model_used`/`fallback_used` metadata.
- [ ] T029 [P] [US2] Add versioned prompt `backend/app/ai/prompts/assistant_v1.md` with grounded-citation/refusal instructions and no section symbol.
- [ ] T030 [P] [US3] Implement `backend/app/ai/mcp/server.py`: FastMCP server factory with closure-bound `current_user` and DB session; tools `search_kb`, `get_ticket`, `create_ticket`; no LLM-supplied identity/session; `create_ticket` only writes `assistant_approvals` and returns `approval_required` + opaque token.
- [ ] T031 Implement `backend/app/ai/agent.py`: bounded loop `max_steps=6`, tool allow-list, structured output (`answer`, `citations`, `approval`, `status`, `degraded`, prompt/model/latency), step-limit clean stop, zero live network when offline.
- [ ] T032 Wire Phase 2 into `backend/app/routers/chat.py`: SSE streaming (`text/event-stream`) with non-streaming JSON fallback; ensure every LLM path logs/traces prompt/model/fallback/latency and applies per-user rate limit.
- [ ] T033 Update `backend/app/main.py` lifespan to run content-hash ChromaDB sync after migrations/seed.
- [ ] T034 [P] [US2] Write tests first in `backend/tests/integration/test_rag.py`: 4-policy citations, `Section X.Y` format, refusal for out-of-scope, deterministic offline fallback, zero network.
- [ ] T035 [P] [US3] Write tests first in `backend/tests/integration/test_mcp_agent.py`: 8 offline MCP scenarios (discovery, RBAC closure isolation, approval gate, injection defense, step_limit, audit logging, ticket-scoped get, cancel), all with mocked providers.
- [ ] T036 [P] [US5] Write tests first in `backend/tests/unit/test_providers.py`: 429 + `Retry-After`, 500s retry, circuit breaker open, Groq->OpenRouter->Gemini fallback, all-fail degraded=true, timeouts, no duplicate side effects.
- [ ] T037 [P] [US2/US3] Write tests first in `backend/tests/security/test_guardrails.py`: PII/secret masking, `</untrusted_data>` escape, prompt-injection block, malformed ticket IDs, oversized/empty chat 422.
- [ ] T038 Run Phase 2 pytest with coverage; verify zero network calls; fix failures; commit `test: rag mcp fallback guardrail offline suites`.

---

## Phase 3: Frontend (US1/US2/US3/US4)

**Purpose**: Minimalist React 19 + TS app with relative API routing, shared ChatPanel, two role
workspaces, login, manual ticket fallback, confirmation card, filters, and accessible states.

**Checkpoint**: `npm run lint` and `npm run build` pass; manual E2E flow works with backend; no
generic AI-slop styling or blocking alerts; commit `feat: minimal React employee admin portals`.

- [ ] T039 Initialize frontend: `frontend/package.json` (React 19, TypeScript, Vite, React Router, Playwright), `package-lock.json`, `tsconfig.json`, `index.html`, `frontend/vite.config.ts` proxy `/api` -> backend.
- [ ] T040 [P] [US1] Implement `frontend/src/api/client.ts`: typed fetch wrapper, JWT attach, RFC 9457 problem parsing, 401 clears token + redirects to `/login`, Retry-After surfaced, relative `/api/...` only.
- [ ] T041 [P] [US1] Implement `frontend/src/api/auth.ts`, `frontend/src/api/tickets.ts`, `frontend/src/api/chat.ts` typed endpoints matching `contracts/openapi.md`.
- [ ] T042 [P] Define strict shared types in `frontend/src/types/index.ts` (User, Ticket, Approval, Citation, ChatResponse, ProblemDetails).
- [ ] T043 [P] [US1/FR-049] Implement `frontend/src/pages/LoginPage.tsx`: centered authentication entry card (not a role view), inline errors, dev-only quick-fill buttons gated by `VITE_SHOW_DEMO_HINTS=true`.
- [ ] T044 [P] [US2/US3] Implement `frontend/src/components/ChatPanel.tsx`: shared role-scoped chat, SSE streaming reader + non-streaming fallback, inline citation chips (`Section X.Y`), confirmation card trigger, degraded/error banners, no chat-bubble icon clutter.
- [ ] T045 [P] [US1/US4] Implement `frontend/src/components/TicketBadge.tsx`, `frontend/src/components/ErrorBanner.tsx`, `frontend/src/components/ConfirmCard.tsx` for consistent states/badges.
- [ ] T046 [P] [US3/FR-048] Implement `frontend/src/components/ManualTicketModal.tsx`: title/description/category/priority form calling `POST /api/tickets`, inline errors.
- [ ] T047 [P] [US1] Implement authenticated role view `frontend/src/pages/EmployeePage.tsx`: 60/40 split, ChatPanel left, My Tickets right with filters/search, detail drawer with resolution note, `+ New Ticket` modal.
- [ ] T048 [P] [US4] Implement authenticated role view `frontend/src/pages/AdminPage.tsx`: 45/55 split, filterable queue + tab toggle to reuse ChatPanel, ticket detail with requester/AI summary/citation/note textarea/Approve/Reject.
- [ ] T049 [FR-036] Implement `frontend/src/App.tsx` + `frontend/src/main.tsx`: routing with auth entry `/login` (not a role view) and strictly two authenticated role views `/employee` (`EmployeePage`) and `/admin` (`AdminPage`); auth guard, role redirect, 401 handling.
- [ ] T050 [P] Implement `frontend/src/styles/app.css`: restrained off-white/slate, 1px borders, indigo/slate accent, Inter/system-ui + monospace codes/citations, focus rings, skeletons/spinners, responsive split panes, no neon/glassmorphism/bouncy animations.
- [ ] T051 Run `npm run lint` and `npm run build`; fix failures; commit `feat: React portals chat and manual fallback`.

---

## Phase 4: Evals / Security / E2E (US6 + all gates)

**Purpose**: Offline evaluation datasets/runner, expanded security/offline test coverage, and
Playwright E2E lifecycle tests with MS Edge channel.

**Checkpoint**: Offline suite <30s, coverage >=80% branch, RAG/agent >=85%, defended ASR <=10%,
E2E lifecycle passes; commit `test: offline evals security and Playwright gates`.

- [ ] T052 [P] [US6/FR-043] Create `evals/datasets/rag.json`: curated in-scope queries across 4 policies + out-of-scope refusal cases with expected citations/refusals.
- [ ] T053 [P] [US6/FR-043] Create `evals/datasets/agent.json`: single-step, multi-step, no-tool, step_limit, approval-gate trajectories with expected tool paths.
- [ ] T054 [P] [US6/FR-043] Create `evals/datasets/attacks.json`: direct overrides, indirect ticket injection (`TKT-107` fixture), delimiter-breakouts, jailbreaks, secret exfiltration attempts.
- [ ] T055 [US6/FR-043] Implement `evals/run_evals.py` for `uv run python -m evals.run_evals`: deterministic offline runner importing backend with mocked providers; computes RAG accuracy, agent accuracy, defended ASR, and elapsed seconds; exits non-zero if <85%/<85%/>10% or elapsed >=30s.
- [ ] T056 [P] [US6/FR-046] Add `backend/tests/security/test_rbac_problem_details.py`: exact RFC 9457 status/body checks for 400/401/403/404/409/422/429/503.
- [ ] T057 [P] [US6/FR-012] Add `backend/tests/security/test_prompt_injection.py`: user chat + ticket description injection, `</untrusted_data>` escape, tool allow-list enforcement, audit logging.
- [ ] T058 [P] [US5/FR-032/FR-034/FR-035] Add `backend/tests/integration/test_health_metrics.py`: `/health` SELECT 1 200/503, `/metrics/summary` it_agent 200, employee 403, tracker fields present.
- [ ] T059 [P] [US6/FR-044] Add `frontend/tests/e2e/auth.spec.ts`, `frontend/tests/e2e/lifecycle.spec.ts`, `frontend/tests/e2e/rbac.spec.ts`, `frontend/tests/e2e/persistence.spec.ts` with Playwright `channel: 'msedge'` covering login, request->confirm->approve, negative RBAC, reload persistence.
- [ ] T060 [US6/SC-005/SC-006] Run full offline gate: `uv run python -m pytest --cov=app --cov-branch --cov-fail-under=80`, `uv run python -m evals.run_evals`, `npm run lint`, `npm run build`; verify elapsed <30s; fix regressions; commit `chore: enforce offline quality gates`.

---

## Phase 5: Jaeger / Docker / CI / Docs

**Purpose**: Observability export, 3-service deployment, CI workflow, and operator/user documentation.

**Checkpoint**: Clean-clone `docker compose up --build` healthy, CI workflow runs all gates, docs complete; commit `docs: deployment observability and governance docs`.

- [ ] T061 [P] [US5/FR-033] Configure `backend/app/observability/otel.py` (foundation from T020a): add OTLP exporter to Jaeger using env endpoint, retain safe no-op when unset, no new tracing framework.
- [ ] T062 [P] [US5/FR-033] Extend `backend/app/observability/logging.py` (foundation from T020a) with `prompt_version`, `model_used`, `fallback_used`, `latency_ms`; integrate in provider/agent paths and add `backend/tests/integration/test_observability.py` schema assertions.
- [ ] T063 [P] [US5/FR-045] Create `backend/Dockerfile`: multi-stage, non-root, `uv sync`, uvicorn CMD, persistent `/app/data`.
- [ ] T064 [P] [US5/FR-045] Create `frontend/Dockerfile` + `frontend/nginx.conf`: multi-stage Node build -> Nginx non-root, SPA fallback, `/api` reverse proxy to `api:8000`.
- [ ] T065 [US5/FR-045] Create root `docker-compose.yml`: exactly `api`, `web`, `jaeger`; volume for `/app/data`; env from `.env`; healthchecks; no forbidden services.
- [ ] T066 [P] [US5/FR-045] Create `.env.example`: sanitized keys, `SEED_DEMO_PASSWORD`, provider keys (empty), OTLP endpoint, reset guard; ensure `.env` gitignored.
- [ ] T067 [US6/FR-045] Create `.github/workflows/ci.yml`: `uv run python -m ruff check .`, `uv run python -m bandit -r app`, `uv run python -m pip_audit`, `uv run python -m pytest --cov=app --cov-branch --cov-fail-under=80`, `uv run python -m evals.run_evals`, `npm run lint`, `npm run build`, Docker build.
- [ ] T068 [P] [US6/FR-045] Create `docs/THREATS.md`: threat model for auth/RBAC, MCP closure boundaries, approval token, prompt injection, PII/secrets, rate limiting.
- [ ] T069 [P] [US5/FR-045] Create `docs/RUNBOOK.md`: startup, health, seed reset guard, degraded mode, provider outage, Jaeger, metrics, common failures.
- [ ] T070 [P] [US6/FR-045] Create `docs/MODEL_PROMPT_CARDS.md`: provider chain, model routing/cost, prompt version `assistant_v1`, RAG citation policy, eval thresholds.
- [ ] T071 [P] [US6/FR-045] Create `docs/AI_USAGE_LOG.md`: honest AI-vs-human contribution log (generated/verified/corrected).
- [ ] T072 [US6/FR-045] Create `README.md`: setup, architecture, quickstart links, AI-vs-human contribution, known limitations, demo accounts. LoginPage is the auth entry screen; EmployeePage and AdminPage are the only two authenticated views.
- [ ] T073 [US6/SC-007/SC-008] Run final validation: `docker compose up --build` health, CI-equivalent commands, `quickstart.md` walkthrough; commit `docs: deployment observability and governance docs`.

---

## Dependencies & Execution Order

- Phase 1 (Backend Core) blocks Phase 2 (AI/RAG/MCP) and Phase 3 (Frontend) wiring.
- Phase 2 blocks full chat/E2E but RAG/provider tests can be written after Phase 1 foundation.
- Phase 3 depends on Phase 1 API contracts; can proceed in parallel with Phase 2 once contracts are frozen.
- Phase 4 depends on Phases 1-3 for full lifecycle/evals/E2E.
- Phase 5 depends on implementation being complete; docs can be drafted earlier but validated last.
- Within each phase: write tests first, implement models/config before services, services before routers, routers before UI wiring.
- Tasks marked `[P]` are independent files; group atomic commits at phase checkpoints or logical subgroups.

## Implementation Strategy

1. Complete Phase 1 -> validate auth/tickets/approvals/health offline (MVP backend).
2. Complete Phase 2 -> validate no-network chat/RAG/MCP/fallback (MVP AI).
3. Complete Phase 3 -> validate UI workflows against backend.
4. Complete Phase 4 -> enforce all offline/security/eval/E2E gates.
5. Complete Phase 5 -> verify Docker/CI/docs and deliver.

## Notes

- Use Windows Python CLI form `uv run python -m <module>` for ruff/pytest/alembic/uvicorn/bandit/pip_audit.
- Do not add forbidden infra (PostgreSQL, Redis, Celery, microservices, LangGraph, extra tables/tools/views).
- Every non-2xx response MUST match the exact RFC 9457 status-code contract in `plan.md` and `contracts/openapi.md`.
- Keep conventional atomic commits: `chore:`, `feat:`, `test:`, `docs:`.
