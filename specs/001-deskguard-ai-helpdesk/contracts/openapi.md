# API Contract (Web Service): DeskGuard

**Base path**: `/` (health/metrics) and `/api` (application). Frontend always calls relative
`/api/...` paths. In Docker, Nginx proxies `/api` to `api:8000`; in local dev, Vite proxies `/api`
to the backend. No CORS configuration is required for the primary flows.

## Error Contract (RFC 9457 Problem Details)

All non-2xx responses use `application/problem+json` with fields:
`type`, `title`, `status`, `detail`, `instance`, plus optional `code`, `errors`,
`retry_after_seconds`.

Exact HTTP status-code contract:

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

Suggested codes: `400` `bad_request`/`invalid_query`; `401` `auth_required`; `403` `forbidden`;
`404` `not_found`; `409` `conflict`; `422` `validation_error` (with `errors` array of
field/location/message); `429` `rate_limited`; `503` `unhealthy`.

## Auth

### `POST /api/auth/login`
- **Auth**: none.
- **Request**: `{ "email": string, "password": string }` (strict DTO).
- **Response 200**: `{ "access_token": string, "token_type": "bearer", "user": { "id": int,
  "email": string, "display_name": string, "role": "employee"|"it_agent" } }`.
- **Errors**: 401 invalid credentials; 422 invalid body.

### `GET /api/auth/me`
- **Auth**: Bearer JWT.
- **Response 200**: current user object (same shape as `login.user`).
- **Errors**: 401.

## Health & Metrics

### `GET /health`
- **Auth**: none.
- **Response 200**: `{ "status": "ok", "db": "ok" }` after `SELECT 1`.
- **Response 503**: Problem Details when DB check fails.

### `GET /metrics/summary`
- **Auth**: Bearer JWT, role `it_agent` only.
- **Response 200**:
  ```json
  {
    "date": "YYYY-MM-DD",
    "total_requests": 0,
    "errors": 0,
    "avg_latency_ms": 0.0,
    "p95_latency_ms": 0.0,
    "tokens": 0,
    "estimated_usd_cost": 0.0,
    "fallback_count": 0,
    "provider_counts": {"groq": 0, "openrouter": 0, "gemini": 0, "offline": 0}
  }
  ```
- **Errors**: 401; 403 for `employee`.

## Tickets

### `GET /api/tickets`
- **Auth**: Bearer JWT.
- **Query**: `status` = `ALL|PENDING_APPROVAL|APPROVED|REJECTED` (default `ALL`); `q` optional
  case-insensitive search over ticket code/title/category/requester email.
- **Response 200**: `{ "items": [TicketSummary], "total": int }`; newest first; empty list allowed.
- **Scope**: employee -> own tickets only; it_agent -> all tickets.
- **Errors**: 401; 422 invalid query.

### `POST /api/tickets`
- **Auth**: Bearer JWT (employee primary; IT agent may also call).
- **Purpose**: Manual fallback ticket creation when LLM providers are degraded. No MCP/LLM call.
- **Request**:
  ```json
  {"title": "string <=200", "description": "string <=2000", "category": "vpn|software|password|security|general", "priority": "low|medium|high"}
  ```
- **Response 201**: full `Ticket` object with `status: "PENDING_APPROVAL"`, server-derived requester.
- **Errors**: 401; 422 validation.

### `GET /api/tickets/{ticket_code}`
- **Auth**: Bearer JWT.
- **Path validation**: `ticket_code` MUST match `^TKT-\d+$`; otherwise 422 before lookup/tool execution.
- **Response 200**: full `Ticket` object (employee: own only; it_agent: any).
- **Errors**: 401; 422 malformed code; 404 non-disclosing not-found for missing/unauthorized.

## Chat & Approvals

### `POST /api/chat`
- **Auth**: Bearer JWT (both roles).
- **Request**:
  ```json
  {
    "message": "non-empty, <=2000 chars",
    "stream": true,
    "non_streaming_fallback": true
  }
  ```
- **Response (stream=true)**: `text/event-stream` events carrying incremental text and terminal
  metadata (`citation` objects `{doc, section, snippet, score}`, `approval` object if proposed,
  `degraded`, `prompt_version`, `model_used`, `fallback_used`, `latency_ms`).
- **Response (stream=false)**: JSON：
  ```json
  {
    "answer": "string",
    "citations": [{"doc":"vpn_access_policy.md","section":"5.1","snippet":"...","score":0.91}],
    "approval": null,
    "status": "ok|step_limit|degraded|refused",
    "degraded": false,
    "prompt_version": "assistant_v1",
    "model_used": "offline-keyword",
    "fallback_used": [],
    "latency_ms": 12.3
  }
  ```
- **Citation rendering**: `"Section X.Y"` only; no section symbol anywhere.
- **Errors**: 401; 422 invalid/oversized/empty message; 429 rate limited.

### `POST /api/chat/approve`
- **Auth**: Bearer JWT; owner-only for approval token.
- **Request**:
  ```json
  {
    "token": "opaque one-time token",
    "decision": "approve" | "cancel",
    "expected_payload": {"title": "...", "description": "...", "category": "...", "priority": "..."}
  }
  ```
- **Response 200 (approve)**: `{ "status": "created", "ticket": Ticket }` with `PENDING_APPROVAL`.
- **Response 200 (cancel)**: `{ "status": "cancelled", "ticket": null }`.
- **Errors**: 401; 422 validation; 409 replay/expired/cross-user/tampered/invalid-state.
- **Security**: only SHA-256 hash stored; one atomic transaction for gate + side effect.

## IT Admin

### `POST /api/admin/tickets/{ticket_code}/decision`
- **Auth**: Bearer JWT, role `it_agent`.
- **Path validation**: `^TKT-\d+$` else 422.
- **Request**: `{ "decision": "APPROVED"|"REJECTED", "resolution_note": "non-empty <=1000 chars" }`.
- **Response 200**: full updated `Ticket`.
- **Errors**: 401; 403 employee; 422 invalid body/code; 404 missing ticket; 409 already decided.

## MCP Tool Contracts (internal, closure-bound)

These are not HTTP endpoints. They are exposed through the in-process FastMCP server created with
caller identity and DB session captured in closures. The LLM cannot supply identity/session.

- `search_kb(query: str) -> list[{doc, section, snippet, score}]`
- `get_ticket(ticket_code: str) -> TicketView` — validates `^TKT-\d+$`; role-scoped visibility from
  closure; employee unauthorized/missing yields not-found semantics.
- `create_ticket(title, description, category, priority) -> {status: "approval_required", token,
  proposed_payload}` — writes only `assistant_approvals`; never writes `tickets` directly.
