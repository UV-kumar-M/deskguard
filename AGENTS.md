# DeskGuard AGENTS Rules

This repository is a small, auditable DeskGuard capstone. Keep changes minimal, secure, and consistent with the spec.

## Non-negotiable scope
- **Roles (exactly 2):** `employee`, `it_agent`.
- **SQLite domain tables (exactly 4):** `users`, `tickets`, `assistant_approvals`, `audit_logs`.
- **FastMCP tools (exactly 3):** `search_kb`, `get_ticket`, `create_ticket` (closure-bound to current user/session; never accept LLM-supplied identity).
- **Authenticated views (exactly 2):** `EmployeePage`, `AdminPage`. `LoginPage` is the auth entry screen (not a role view).
- Do not add extra roles, tables, tools, views, or parallel admin/audit systems.

## Forbidden tech / patterns
- No PostgreSQL, pgvector, Redis, Celery, microservices, LangGraph, or `requirements.txt`.
- No secrets committed (`.env`, API keys, real credentials). Use `.env.example` placeholders only.
- No live network calls in unit tests/offline CI/evals; mock providers and use deterministic fallbacks.

## Engineering rules
- **Windows Python commands:** always use `uv run python -m <module>` (ruff, pytest, alembic, uvicorn, bandit, pip_audit, app modules).
- **No magic numbers:** tunable thresholds/timeouts/retries/limits/TTLs live in `backend/app/core/config.py` and `.env` (pydantic-settings).
- **Config/secrets:** load via pydantic-settings; use `SecretStr` for secrets (API keys, `SECRET_KEY`, passwords where applicable). Never log secret values.
- **API key transport/logging:** always pass provider API keys in HTTP headers (never URL query parameters). Keep `httpx`/`httpcore` logging at `WARNING` or higher so request URLs/headers cannot leak secrets.
- **DTOs/contracts:** strict Pydantic v2 DTOs with `extra="forbid"`. API errors use RFC 9457 `application/problem+json`.
- **Citations:** policy citations must be rendered as `Section X.Y` (never use the section symbol).
- **Database:** SQLite with WAL and foreign keys ON. Alembic migrations use `render_as_batch=True`.
- **Modularity:** keep clear separation (`core/`, `db/`, `schemas/`, `routers/`, `services/`, `ai/`, `observability/`). Avoid god-modules.
- **Testing:** offline deterministic pytest tests; maintain >= 80% branch coverage. Add negative/security cases when touching auth/RBAC/approvals.
- **Commits:** atomic conventional commits (`chore:`, `feat:`, `test:`, `docs:`). Do not bundle unrelated changes.

## Safe defaults
- Prefer idempotent seed/migrations and explicit guards for destructive reset operations.
- Fail closed for auth/RBAC/approval validation; do not leak cross-user resource existence.
- When in doubt, follow `specs/001-deskguard-ai-helpdesk/spec.md`, `plan.md`, and `tasks.md`.
