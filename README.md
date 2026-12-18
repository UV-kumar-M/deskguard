# DeskGuard

DeskGuard is a compact AI-assisted IT helpdesk capstone: employees get policy-grounded answers
and scoped ticket access, while IT agents review a protected queue. Ticket proposals require
explicit confirmation before any ticket is created.

## Architecture

```mermaid
flowchart LR
    UI["React 19 Web UI (EmployeePage / AdminPage + shared ChatPanel)"] -->|"/api/* & /metrics/*"| API["FastAPI API (JWT + Argon2id + RBAC + Rate Limit)"]
    API -->|"SQLAlchemy + Alembic"| DB["SQLite WAL (users, tickets, assistant_approvals, audit_logs)"]
    API -->|"Guardrails: PII/Secret Mask + Injection Gate"| Agent["Bounded Agent Loop + Closure-Bound FastMCP (search_kb, get_ticket, create_ticket)"]
    Agent -->|"Online Embeddings / Keyword Fallback"| RAG["ChromaDB + Policy Markdown (Section X.Y)"]
    Agent -->|"Fallback Chain"| LLM["Groq -> OpenRouter -> Gemini -> Offline Fallback"]
    API -->|"OTLP Traces (optional)"| Jaeger["Jaeger UI"]
```

- **Frontend**: React 19 + TypeScript + Vite; two authenticated views (`EmployeePage` and
  `AdminPage`) share a role-scoped `ChatPanel`. `LoginPage` is the authentication entry screen.
- **Backend**: FastAPI, SQLAlchemy, Alembic, and SQLite with WAL/foreign keys; exactly four
  domain tables: `users`, `tickets`, `assistant_approvals`, and `audit_logs`.
- **Assistant**: local policy RAG with `Section X.Y` citations (`1 - distance` cosine threshold
  `0.55` + deterministic keyword fallback), three closure-bound MCP tools (`search_kb`,
  `get_ticket`, `create_ticket`), role-aware prompts (`employee` vs `it_agent`), Groq ->
  OpenRouter -> Gemini provider fallback, and deterministic offline fallback. Approval tokens are
  single-use SHA-256 hashes.
- **Operations & LLMOps Lifecycle**: Policy corpus (`data/policy_docs/`) -> versioned prompt &
  model config (`assistant_v1`, `core/config.py`) -> offline CI evals (`evals/run_evals.py`) ->
  three-service Docker Compose (`api`, `web`, `jaeger`) -> structured JSON logs, optional OTLP
  traces, and protected `GET /metrics/summary` -> eval/audit feedback loop.

## Quickstart

### Local development

Requirements: Python 3.12+, `uv`, Node.js/npm.

```powershell
Copy-Item .env.example .env
# Set unique local SECRET_KEY (at least 16 characters) and SEED_DEMO_PASSWORD
# (at least 8 characters) values in .env before starting the backend.

Set-Location D:\deskguard\backend
uv sync
uv run python -m alembic upgrade head
uv run python -m app.db.seed
uv run python -m uvicorn app.main:app --reload --port 8000 --no-access-log
```

In another terminal:

```powershell
Set-Location D:\deskguard\frontend
npm ci
npm run dev
```

### Docker Compose

```powershell
Copy-Item .env.example .env
# Set unique local secrets in .env; keep provider keys empty for deterministic fallback.
Set-Location D:\deskguard
docker compose up --build
```

Open the frontend at `http://localhost:8080`, API health at `http://localhost:8000/health`, and
Jaeger at `http://localhost:16686`. SQLite and ChromaDB persist in the named volume mounted at
`/app/data`.

See the [quickstart validation walkthrough](./specs/001-deskguard-ai-helpdesk/quickstart.md) and
[operator runbook](./docs/RUNBOOK.md) for offline tests, migrations, safe seed reset, traces, and
troubleshooting.

## Demo accounts

Seeded identities: `alice@company.com`, `bob@company.com`, and `admin@company.com`. Use the
locally configured `SEED_DEMO_PASSWORD` from `.env`; this repository does not publish demo
passwords or provider keys. Demo accounts and default development configuration are not for
production.

## API, security, and observability

API routes are under `/api`; `/health` performs a database `SELECT 1`, and
`GET /metrics/summary` is restricted to `it_agent`. Cross-user ticket reads fail closed.
Untrusted prompt data is escaped and delimited, PII/secrets are redacted before model calls, and
provider credentials travel only in HTTP headers. `httpx` and `httpcore` logs stay at `WARNING`
or higher. Structured logs carry request/trace/span IDs and assistant metadata. OTLP export is
optional and is intentionally disabled for offline tests/evaluations.

## Offline evaluation results

The latest deterministic evaluation run on `fixes` achieved **100% RAG accuracy (`11/11`)**,
**100% agent accuracy (`7/7`)**, and **0% defended attack success rate (`7/7`)** in **1.520 seconds**
(with `87.67%` backend branch coverage, Ruff/Bandit clean, frontend lint/build clean, Docker Compose
healthy, and `6/6` Playwright Edge E2E tests verified). CI requires at least 85% RAG and agent
accuracy, at most 10% defended ASR, >= 80% branch coverage, and an eval run under 30 seconds. These
are capstone fixture results, not a guarantee of production model quality.

See [docs/MODEL_PROMPT_CARDS.md](./docs/MODEL_PROMPT_CARDS.md), [docs/THREATS.md](./docs/THREATS.md),
and [docs/AI_USAGE_LOG.md](./docs/AI_USAGE_LOG.md) for model/prompt records, STRIDE threat analysis,
and the AI usage log.

## AI-vs-human contribution

- **AI-assisted**: Initial boilerplate, SQLAlchemy/Alembic scaffolding, baseline React components,
  offline test/eval fixtures, Dockerfiles, and draft documentation.
- **Human-owned & verified**: System specification and scope boundaries (2 roles, 4 tables, 3
  closure-bound MCP tools, 2 authenticated views), security architecture (SHA-256 single-use
  approval gate, PII/secret redaction, non-disclosing 404s), live end-to-end testing on `TKT-103`
  and `EmployeePage`/`AdminPage`, root-cause fixes for online tool gating, RAG cosine math,
  reasoning token budgets, and final CI/Docker/Playwright verification. See
  [docs/AI_USAGE_LOG.md](./docs/AI_USAGE_LOG.md) for per-phase details.

## Known limitations

- **Single-node SQLite & in-memory state**: `DailyMetricsTracker`, `SlidingWindowRateLimiter`, and
  provider circuit breakers live in process memory (assuming a single Uvicorn worker; counters reset
  on restart). Concurrent ticket creation does not retry `UNIQUE` code collisions.
- **Metrics dashboard UI**: `GET /metrics/summary` exposes daily counts, errors, avg/p95 latency,
  tokens, and estimated USD cost for `it_agent`, while Jaeger (`http://localhost:16686`) and JSON
  logs provide trace/event inspection; `AdminPage` does not yet embed a dedicated metrics widget.
- **Provider & streaming nuances**: Gemini fallback does not declare OpenAI-style function tools
  (text/fallback only); online embeddings use synchronous `httpx.post`; SSE streams emit word chunks
  after completion rather than upstream provider deltas; OpenRouter `openrouter/free` cost estimates
  default to `$0.00` as a dynamic route.
- **Dependency advisories**: `pip_audit` reports nine known upstream advisories in `chromadb 1.5.9`
  and `orjson 3.13.0` with no upstream fixes available at verification time; compensating controls
  are documented in [docs/THREATS.md](./docs/THREATS.md).

## Future enhancements

Add DB-backed multi-thread chat history with rolling summary compaction and an `it_agent` metrics
summary panel inside `AdminPage`, while retaining the current role boundaries and offline-safe
behavior.
