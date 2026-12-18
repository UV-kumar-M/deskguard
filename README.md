# DeskGuard

DeskGuard is a compact AI-assisted IT helpdesk capstone: employees get policy-grounded answers
and scoped ticket access, while IT agents review a protected queue. Ticket proposals require
explicit confirmation before any ticket is created.

## Architecture

- **Frontend**: React 19 + TypeScript + Vite; two authenticated views (`EmployeePage` and
  `AdminPage`) share a role-scoped `ChatPanel`. `LoginPage` is the authentication entry screen.
- **Backend**: FastAPI, SQLAlchemy, Alembic, and SQLite with WAL/foreign keys; exactly four
  domain tables: `users`, `tickets`, `assistant_approvals`, and `audit_logs`.
- **Assistant**: local policy RAG with `Section X.Y` citations, three closure-bound MCP tools
  (`search_kb`, `get_ticket`, `create_ticket`), Groq -> OpenRouter -> Gemini provider fallback,
  and a deterministic offline fallback. Approval tokens are single-use SHA-256 hashes.
- **Operations**: structured JSON logs, optional OpenTelemetry OTLP export to Jaeger, protected
  in-memory daily metrics, and a three-service Docker Compose deployment (`api`, `web`, `jaeger`).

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

The recorded Phase 4 deterministic run achieved **100% RAG accuracy**, **100% agent accuracy**,
and **0% defended attack success rate** in **3.015 seconds**. CI requires at least 85% RAG and
agent accuracy, at most 10% defended ASR, and a run under 30 seconds. These are capstone fixture
results, not a guarantee of production model behavior.

## Future enhancements

Add DB-backed multi-thread chat history with rolling summary compaction, while retaining the
current role boundaries and offline-safe behavior.
