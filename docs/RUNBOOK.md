# DeskGuard Runbook

## Configuration and startup

1. Copy the sanitized sample and edit only your local copy:

   ```powershell
   Copy-Item .env.example .env
   ```

   Set a unique `SECRET_KEY` and a private `SEED_DEMO_PASSWORD`. Provider API keys are optional;
   leave them empty for deterministic local behavior. Never commit `.env`.
2. Start the Docker deployment from the repository root:

   ```powershell
   docker compose up --build
   ```

   The frontend is at `http://localhost:8080`, the API at `http://localhost:8000`, and Jaeger at
   `http://localhost:16686`. The API health check runs `SELECT 1`; Compose waits for it before
   starting the web service. SQLite and ChromaDB share the named `/app/data` volume. Policy
   documents are mounted read-only.
3. Or start locally in separate terminals:

   ```powershell
   Set-Location D:\deskguard\backend
   uv sync
   uv run python -m alembic upgrade head
   uv run python -m app.db.seed
   uv run python -m uvicorn app.main:app --reload --port 8000 --no-access-log
   ```

   ```powershell
   Set-Location D:\deskguard\frontend
   npm ci
   npm run dev
   ```

   Vite uses the API at `http://127.0.0.1:8000` by default. To see local traces, run Jaeger with
   Compose and set `OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:4317` for a backend running
   directly on Windows. The Compose API defaults to `http://jaeger:4317`.

## Demo accounts and seed reset

Seeded users are `alice@company.com`, `bob@company.com`, and `admin@company.com`. Their shared
demo password is the local value of `SEED_DEMO_PASSWORD`; do not put a real password in source
control.

Seed is idempotent:

```powershell
Set-Location D:\deskguard\backend
uv run python -m app.db.seed
```

Reset is refused unless `ALLOW_SEED_RESET=true` and `APP_ENV` is not `production`. Only enable
the guard deliberately for disposable demo data:

```powershell
$env:ALLOW_SEED_RESET = 'true'
uv run python -m app.db.seed --reset
Remove-Item Env:ALLOW_SEED_RESET
```

For a Compose deployment, execute maintenance against the API container's mounted data rather
than a separate local database:

```powershell
docker compose exec api python -m app.db.seed
```

The `--reset` operation requires the same environment guard inside the container.

## Health, metrics, and traces

- `GET /health` checks the database and returns 200 only when `SELECT 1` succeeds; otherwise it
  returns 503.
- `GET /metrics/summary` requires an `it_agent` login. Employees receive 403.
- Open Jaeger at `http://localhost:16686`, select service `deskguard-api`, and find a trace by
  time range or by the `X-Trace-ID` response header. The API also returns `X-Request-ID` and
  `X-Span-ID`. Set `OTEL_EXPORTER_OTLP_ENDPOINT` to the Jaeger OTLP receiver; the exporter is
  disabled when the endpoint is empty and is a no-op in test/offline settings.
- Provider keys are sent in HTTP headers; `httpx` and `httpcore` logs stay at `WARNING` or above.
  Logs exclude request bodies, PII, and provider response excerpts.
- When no provider key is configured, or providers fail, chat degrades to the local policy and
  deterministic fallback path. This mode does not create tickets without a confirmed approval.

## Alert thresholds

Monitor `GET /metrics/summary` (or structured JSON logs / Jaeger traces) against these operational
triggers:

- **Error rate**: Alert if `errors / total_requests` exceeds 5% over a 5-minute window or `GET /health`
  returns `503`.
- **Latency**: Alert if `p95_latency_ms` exceeds `5000 ms` (or `avg_latency_ms` exceeds `2500 ms`),
  or if `llm_output_truncated` warnings (`finish_reason=length`) spike.
- **Cost & fallback spikes**: Alert if `estimated_usd_cost` jumps above expected daily demo budget
  or `fallback_count` rises continuously (indicating primary provider throttling/circuit open).
- **Quality/eval regression**: Block merges in CI if `evals.run_evals` drops below `85%` RAG or
  agent accuracy, exceeds `10%` defended ASR, or exceeds `30s` runtime.

## Prompt and model rollback

Prompts and models are configuration-driven in `backend/app/core/config.py` and `.env` (never
hardcoded in business logic):

1. **Prompt rollback**: Add or revert a prompt file under `backend/app/ai/prompts/<version>.md` and
   set `PROMPT_VERSION=<previous_version>` in `.env` (default: `assistant_v1`).
2. **Model / reasoning rollback**: Override `GROQ_MODEL_FAST`, `GROQ_MODEL_STRONG`,
   `GROQ_REASONING_EFFORT` (`low`/`medium`/`high`), `OPENROUTER_MODEL`, or `GEMINI_MODEL` in `.env`,
   or set `OFFLINE_MODE=true` for immediate deterministic keyword fallback with zero external calls.
3. **Validate & restart**: Run `uv run python -m evals.run_evals` and `uv run python -m pytest -q`,
   then restart the `api` service (`docker compose restart api` or restart `uvicorn` so the
   cached prompt/settings reload).

## Troubleshooting

| Symptom | Checks |
| --- | --- |
| Provider returns 400 | Confirm the configured model ID is available to that provider and that tool/function fields are supported. Check the sanitized provider/status log event; do not enable HTTP debug logging or copy keys into a URL. |
| Provider returns 404 | Verify model access and the exact model ID in provider docs. An unavailable model falls through to the next provider and finally the offline fallback. |
| SQLite reports a lock or write timeout | Ensure there is one API process using the database, stop other local/Compose instances, and avoid editing the database while the API is running. WAL is enabled, but SQLite is a single-node store. |
| Port is already in use | Change `API_PORT`, `WEB_PORT`, or `JAEGER_UI_PORT` in `.env`, then restart Compose. Keep internal service ports unchanged. |
| Jaeger has no traces | Confirm the API points to `http://jaeger:4317` inside Compose or `http://localhost:4317` for a host process, and ensure `OFFLINE_MODE` is not enabled. The exporter intentionally does not send traces in tests/offline mode. |
| API is unhealthy | Inspect `docker compose logs api`; verify the data volume is writable and the migration/seed startup completed. Do not delete the volume as a troubleshooting shortcut. |

## Backup and full data reset

For a consistent SQLite and ChromaDB backup, stop writes first:

```powershell
docker compose stop api
docker volume ls
```

Back up the volume whose name ends with `deskguard-data` using your Docker-volume backup
procedure. Include the whole volume so SQLite WAL files and the Chroma index stay together.
Restart with `docker compose start api web` after the backup.

`docker compose down` keeps the named data volume. `docker compose down --volumes` removes it
and permanently deletes the SQLite database and ChromaDB index; use that only for a deliberate
full reset after making any required backup. To re-seed without dropping the volume, use the
guarded `app.db.seed --reset` procedure above.
