# Phase 1 Data Model: DeskGuard

**Branch**: `001-deskguard-ai-helpdesk` | **Spec**: [spec.md](./spec.md)

## Scope

Exactly 4 SQLite tables. `metadata`/migration bookkeeping tables created by Alembic are tooling
artifacts, not application domain tables. No additional domain tables are permitted.

## User

- **Purpose**: Authenticated employee or IT agent.
- **Fields**:
  - `id`: integer primary key (internal).
  - `email`: unique, normalized lowercase; valid email format.
  - `display_name`: non-empty display label.
  - `role`: enum `employee` | `it_agent`; exactly two values.
  - `password_hash`: Argon2id hash string; never logged or returned by APIs.
  - `created_at`, `updated_at`: UTC timestamps.
- **Validation/rules**:
  - Passwords verified with Argon2id; JWT subject uses `user.id` (and role claim re-read from DB, not trusted from token alone for RBAC decisions).
  - Seed accounts are idempotent by email.

## Ticket

- **Purpose**: Employee-facing access/help request with human IT decision state.
- **Fields**:
  - `id`: integer primary key (internal).
  - `ticket_code`: unique string; must match `^TKT-\d+$`.
  - `requester_id`: FK -> `users.id`; required.
  - `title`: required, max 200 chars.
  - `description`: required, max 2000 chars; untrusted content.
  - `category`: enum `vpn` | `software` | `password` | `security` | `general`.
  - `priority`: enum `low` | `medium` | `high`; default `medium`.
  - `status`: enum `PENDING_APPROVAL` | `APPROVED` | `REJECTED`; default `PENDING_APPROVAL`.
  - `ai_summary`: optional text (guardrailed/sanitized).
  - `policy_doc`: optional string (document filename).
  - `policy_section`: optional string; must match `X.Y` when present and is rendered as `Section X.Y`.
  - `resolution_note`: optional text (required semantically for admin decision; enforced in DTO).
  - `decided_by_id`: optional FK -> `users.id`; set on decision.
  - `decided_at`, `created_at`, `updated_at`: UTC timestamps.
- **Validation/rules**:
  - All incoming DTOs use `extra="forbid"` and strict types.
  - Employees see only tickets where `requester_id == current_user.id`; IT agents see all.
  - `GET /api/tickets` filters: `status` in `ALL|PENDING_APPROVAL|APPROVED|REJECTED`; `q` simple case-insensitive LIKE over code/title/category/requester email; ordered newest first.
  - Decision transition: `PENDING_APPROVAL -> APPROVED|REJECTED` only. Any re-decision from closed state => 409.
  - Manual creation via `POST /api/tickets` sets requester from JWT and status `PENDING_APPROVAL`.
- **Seed fixtures**: `TKT-101`..`TKT-108` with categories/status per plan; includes cross-user RBAC fixture (`TKT-102`, bob), prompt-injection fixture (`TKT-107`), out-of-scope refusal fixture (`TKT-108`).

## AssistantApproval

- **Purpose**: Single-use pending confirmation for assistant-proposed ticket creation.
- **Fields**:
  - `id`: integer primary key.
  - `user_id`: FK -> `users.id`; binds confirmation to requester.
  - `token_hash`: SHA-256 hex of raw one-time token; raw token returned to client only at creation.
  - `payload_hash`: SHA-256 hex of canonical proposed payload (title/description/category/priority/requested role context).
  - `proposed_payload_json`: canonical JSON text for display/replay verification; sanitized.
  - `status`: enum `pending` | `used` | `cancelled` | `expired` (expired can be derived at read time; stored on successful conflict handling if desired).
  - `expires_at`: UTC timestamp = created_at + 10 minutes.
  - `created_at`, `used_at`: UTC timestamps.
- **Validation/rules**:
  - Token must be treated as opaque; no raw token stored.
  - Confirmation requires all of: matching `user_id`, matching `token_hash`, matching `payload_hash`, `status == pending`, `expires_at > now`.
  - Approve: atomic `pending -> used` + ticket create in one DB transaction; returns 409 on any mismatch/replay/expiry.
  - Cancel: atomic `pending -> cancelled`; creates no ticket; 409 on any mismatch/replay/expiry.
  - Any invalid confirmation does not reveal token validity details beyond 409.

## AuditLog

- **Purpose**: Immutable security/workflow event record.
- **Fields**:
  - `id`: integer primary key.
  - `actor_id`: optional FK -> `users.id` (nullable for system events).
  - `action`: string enum-like (e.g., `login_success`, `login_failure`, `ticket_created`, `ticket_decided`, `approval_requested`, `approval_confirmed`, `approval_cancelled`, `approval_conflict`, `rate_limited`, `rbac_denied`).
  - `target_type`: optional string (`ticket`, `approval`, `user`).
  - `target_id`: optional string (e.g., ticket_code or approval id as text).
  - `outcome`: `success` | `denied` | `conflict` | `error`.
  - `detail_json`: sanitized JSON string; MUST NOT contain secrets/PII/prompt-injection escapes.
  - `trace_id`, `span_id`, `request_id`: strings for correlation.
  - `created_at`: UTC timestamp.
- **Validation/rules**:
  - Append-only; no update/delete endpoints.
  - Logged for auth outcomes, approval lifecycle, ticket decisions, RBAC denials, rate limiting.

## PolicyDocumentSection (logical, not a DB table)

- **Purpose**: Citable unit of approved policy guidance from `data/policy_docs/*.md`.
- **Fields**: `doc` (filename), `section` (`X.Y`), `title`, `snippet`, `content_hash`, `score` (retrieval result only).
- **Validation/rules**:
  - Citation text format: `"<doc>, Section X.Y"`; section symbol forbidden everywhere.
  - Chroma metadata mirrors these fields; content hash drives idempotent sync.

## State Transitions

### Ticket

```text
PENDING_APPROVAL --(IT agent approve)--> APPROVED
PENDING_APPROVAL --(IT agent reject)-->  REJECTED
APPROVED         --(any decision)-->     409 Conflict (no change)
REJECTED         --(any decision)-->     409 Conflict (no change)
```

### AssistantApproval

```text
(none) --(create_ticket tool)--> pending
pending --(approve valid)--> used (+ ticket PENDING_APPROVAL created in same tx)
pending --(cancel valid)--> cancelled
pending --(expiry reached)--> expired (conflict on use; may be marked on observation)
used/cancelled/expired --(replay)--> 409 Conflict (no change)
```
