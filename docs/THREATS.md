# DeskGuard Threat Model

This compact STRIDE review describes the principal trust boundaries in the demo. It is not a
substitute for deployment-specific risk assessment.

| STRIDE category | Threat | Mitigations and residual risk |
| --- | --- | --- |
| Spoofing | A caller forges identity or role to read or decide tickets. | JWT authentication is required; RBAC re-reads the role from SQLite; only `it_agent` can use admin and metrics routes. Invalid credentials fail closed. |
| Tampering | A user alters a proposed ticket or replays an approval. | The proposal is bound to a payload hash; the approval token is represented in storage by a SHA-256 hash and is single-use, time-limited, and atomically transitioned from pending to used. Replay, expiry, tamper, and cross-user attempts fail with conflict or non-disclosing responses. |
| Tampering | Prompt injection in user text, retrieved policy, or ticket content changes assistant instructions. | Untrusted content is escaped and wrapped in `<untrusted_data>` delimiters, and injection attempts are refused or ignored. Tool schemas reject extra arguments; handlers are closure-bound to the authenticated user and database session. |
| Repudiation | An action cannot be correlated to its originating request. | Audit events and structured request/assistant/tool logs carry request and trace identifiers. Logs omit message bodies, ticket descriptions, and credentials. The demo's in-memory metrics and logs are not durable audit storage. |
| Information disclosure | An employee guesses another user's ticket or sensitive metrics. | Ticket queries are scoped to the current user and return non-disclosing 404s; `GET /metrics/summary` is restricted to `it_agent`. PII is masked before model calls; logs contain no user-supplied chat text or provider response excerpts. |
| Information disclosure | Provider credentials leak through request URLs or HTTP debug logs. | Keys are passed only in authorization headers or Google's `x-goog-api-key` header, never query parameters. `httpx` and `httpcore` log levels are held at `WARNING` or higher. Secret values are `SecretStr` configuration and are not logged. |
| Denial of service | Repeated chat calls, slow providers, or retry storms exhaust service resources. | Per-user rate limiting, request-size validation, configured provider timeouts/retries, and provider circuit breakers bound work. SQLite is single-node storage and can still be contended under concurrent writes. |
| Elevation of privilege | The model invokes an administrative or identity-changing operation. | Exactly three MCP tools are allowed: `search_kb`, `get_ticket`, and `create_ticket`. Caller identity is captured by server closures; the model cannot supply a user id or role. Ticket creation requires explicit user approval and is not performed by the model tool itself. |

## Dependency audit status

The locked dependency audit has reported nine upstream advisories affecting `chromadb 1.5.9`
and `orjson 3.13.0`; no upstream fix versions were available at the time of this capstone
verification. CI runs `pip_audit` without suppressing its output and marks that step
`continue-on-error` so the rest of the quality gates remain visible. This is a documented,
temporary exception, not a clean audit claim.

Compensating controls are: versions are fixed in `uv.lock`; ChromaDB is embedded and is not
exposed as a public service; application tests and evaluations run with external provider calls
disabled; the policy corpus is mounted read-only in Compose; and the API remains protected by
authentication, role-scoped access, input validation, and rate limits. Recheck upstream fixes
and remove the CI exception when a compatible remediation is available.
