# Phase 1 Quickstart: DeskGuard

**Branch**: `001-deskguard-ai-helpdesk` | **Spec**: [spec.md](./spec.md)

This is a validation guide. Implementation details live in `tasks.md` during implementation.

## Prerequisites

- Python 3.12+, `uv` installed.
- Node.js + npm.
- Docker + Docker Compose (for container validation / Jaeger).
- Optional: Microsoft Edge (Playwright configured with `channel: 'msedge'`).

## Setup

```powershell
# From repository root
Copy-Item .env.example .env
# Edit .env for local demo (SEED_DEMO_PASSWORD, provider keys optional; leave unset for offline)

# Backend (uv only)
cd backend
uv sync
uv run python -m alembic upgrade head

# Frontend
cd ../frontend
npm ci
```

## Validate Backend (offline)

```powershell
cd backend
$env:GROQ_API_KEY = ''
$env:OPENROUTER_API_KEY = ''
$env:GEMINI_API_KEY = ''
$env:OTEL_EXPORTER_OTLP_ENDPOINT = ''
uv run python -m ruff check .
uv run python -m bandit -r app
uv run python -m pip_audit --skip-editable
uv run python -m pytest --cov=app --cov-branch --cov-fail-under=80
```

Expected: Ruff, Bandit, tests, and evals pass with no provider or telemetry network calls;
branch coverage >=80%. `pip_audit` queries advisory data and currently reports nine known
upstream advisories in `chromadb 1.5.9` / `orjson 3.13.0`; its output is informational until
upstream fixes are available.

## Validate Evals (offline CI gate)

```powershell
cd backend
uv run python -m evals.run_evals
```

Expected exit 0 with RAG accuracy >=85%, agent accuracy >=85%, defended ASR <=10%.

## Validate API Smoke

```powershell
cd backend
uv run python -m uvicorn app.main:app --reload --port 8000 --no-access-log
```

In another terminal:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/health
Invoke-RestMethod -Method Post http://127.0.0.1:8000/api/auth/login -ContentType application/json -Body '{"email":"alice@company.com","password":"<SEED_DEMO_PASSWORD>"}'
```

Expected: health returns `status: ok` with HTTP 200; login returns JWT and `role: employee`.

## Validate Frontend (local dev)

```powershell
cd frontend
npm run lint
npm run build
npm run dev
```

Open `http://localhost:5173`. With `VITE_SHOW_DEMO_HINTS=true`, quick-fill buttons appear on the
login screen. Chat and all API calls use `/api/...` via Vite proxy.

## Validate Full Lifecycle (manual or E2E)

1. Sign in as Alice (`alice@company.com`).
2. Ask an in-scope VPN policy question; confirm citation like `vpn-access-policy.md, Section 5.1`.
3. Ask to request VPN access; confirm a confirmation card appears and no ticket exists yet.
4. Click Confirm; verify a new `PENDING_APPROVAL` ticket appears in My Tickets.
5. Sign out; sign in as Admin (`admin@company.com`).
6. Filter queue by `Pending Approval`, open the new ticket, add resolution note, click Approve.
7. Sign back in as Alice; verify the ticket shows `Approved` and the resolution note.
8. Attempt to open Admin page as Alice; verify inline 403 error / redirect, no data leak.
9. Reload; verify persisted state and session behavior (401 clears token and redirects to login).

For automated E2E against local services, start the backend with `OFFLINE_MODE=true`:

```powershell
# Terminal 1
cd D:\deskguard\backend
$env:OFFLINE_MODE = 'true'
uv run python -m uvicorn app.main:app --reload --port 8000 --no-access-log

# Terminal 2
cd D:\deskguard\frontend
npm run dev -- --host 127.0.0.1

# Terminal 3 (use the password configured for the local seeded users)
cd D:\deskguard\frontend
$env:DESKGUARD_TEST_PASSWORD = '<SEED_DEMO_PASSWORD>'
npm run test:e2e
```

Playwright uses installed Microsoft Edge through `channel: 'msedge'`; it does not download Chromium.

## Validate Docker Compose

```powershell
# From repository root; ensure .env has safe demo values
docker compose up --build
```

Expected: `api`, `web`, `jaeger` start; `GET http://localhost:8080/health` and direct API
`http://localhost:8000/health` return 200. Jaeger UI is at `http://localhost:16686`. SQLite and
ChromaDB persist under the mounted `/app/data` volume.

## Reset Demo Data

```powershell
cd backend
uv run python -m app.db.seed --reset
```

Guard: reset is forbidden when production/environment guard flag indicates production.
