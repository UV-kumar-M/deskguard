# Feature Specification: DeskGuard AI Helpdesk & Access Assistant

**Feature Branch**: `001-deskguard-ai-helpdesk`  
**Created**: 2026-04-16  
**Status**: Draft  
**Input**: User description: "Feature: DeskGuard — AI IT Helpdesk & Access Request Assistant (Combined AI11-12 + FS11-12 Capstone)" covering role-based access, policy-grounded chat with citations, approval-gated access requests, IT admin review, reliability/fallback behavior, observability, security guardrails, seeded demo data, minimalist UI, offline quality/eval gates, and delivery artifacts.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Sign In and See Role-Appropriate Workspace (Priority: P1)

As an employee or IT agent, I can sign in with my company credentials and land in a
workspace that matches my role so I can perform only the actions I am allowed to perform.

**Why this priority**: Authentication and role boundaries are the foundation for every other
workflow. Without trusted identity and access control, policy answers, ticket actions, and
metrics cannot be safely exposed.

**Independent Test**: Can be fully tested by signing in as each seeded persona, confirming the
correct workspace loads, and verifying that missing/invalid credentials are rejected and
cross-role actions are blocked.

**Acceptance Scenarios**:

1. **Given** a valid employee account, **When** the user signs in, **Then** the system
   confirms their identity and shows the Employee Portal with only their own tickets and
   available actions.
2. **Given** a valid IT agent account, **When** the user signs in, **Then** the system
   confirms their identity and shows the IT Admin Queue with organization-wide ticket
   visibility and admin actions.
3. **Given** missing, invalid, or expired sign-in credentials, **When** a protected action is
   attempted, **Then** the system rejects the request with a clear "authentication required"
   response and no protected data is returned.
4. **Given** an authenticated employee, **When** they attempt to access an IT-admin-only view,
   queue action, or operations summary, **Then** the system denies access with a clear
   "not authorized" response.
5. **Given** an authenticated employee, **When** they attempt to view another user's ticket by
   guessing its identifier, **Then** the system responds as if the ticket is not available to
   them and does not reveal whether it exists.
6. **Given** `VITE_SHOW_DEMO_HINTS=true`, **When** an unauthenticated user opens `LoginPage`,
   **Then** quick-fill buttons for Alice, Bob, and Admin are shown; with the flag unset or false,
   they are hidden.

---

### User Story 2 - Get Policy Answers with Grounded Citations (Priority: P1)

As an employee or IT agent, I can ask IT policy and procedure questions in chat and receive an
answer grounded in approved policy content, with exact section citations, so I can act with
confidence.

**Why this priority**: Grounded self-service answers are the core user value and the primary
AI capability being evaluated. Correct citations and safe refusals prevent harmful
misinformation.

**Independent Test**: Can be fully tested by asking in-scope questions across VPN, software,
password, and security topics and confirming responses include the correct policy document and
section citation; asking out-of-scope questions confirms a polite refusal with no invented
facts.

**Acceptance Scenarios**:

1. **Given** an authenticated user, **When** they ask an in-scope IT policy question, **Then**
   the assistant returns a relevant answer that includes at least one exact policy citation in
   the form `"<document name>, Section X.Y"`.
2. **Given** an authenticated user, **When** they ask a question that is not covered by
   approved IT policy content (for example company profit, salary, or parental leave),
   **Then** the assistant politely refuses to guess, explains the request is outside supported
   policy scope, and provides no fabricated answer.
3. **Given** an authenticated user, **When** the assistant is composing a response, **Then**
   policy references are shown in a consistent human-readable citation format and never use the
   section symbol.
4. **Given** a temporarily unavailable answer-generation service, **When** the user asks an
   in-scope question, **Then** the system still returns a safe, clearly labeled best-effort or
   unavailable response without exposing internal errors or secrets.

---

### User Story 3 - Request Access with Explicit Confirmation (Priority: P1)

As an employee, I can ask the assistant to create an access request (VPN, software, or
password-related), but the system only creates the ticket after I explicitly confirm, so I stay
in control of actions taken on my behalf.

**Why this priority**: Approval-gated action execution is the critical safety control for the
tool-using agent. It prevents unintended or injected side effects.

**Independent Test**: Can be fully tested by requesting access in chat, confirming a pending
confirmation is shown with no ticket created yet, confirming the request, and verifying a
pending-approval ticket is created; replaying or tampering with the confirmation is rejected.

**Acceptance Scenarios**:

1. **Given** an authenticated employee asking to request VPN, software, or password access,
   **When** the assistant determines a ticket should be created, **Then** the system presents a
   confirmation card summarizing the proposed request and does not create a ticket yet.
2. **Given** a pending confirmation shown to the requesting employee, **When** the employee
   explicitly confirms within 10 minutes, **Then** the system creates exactly one ticket in
   `Pending Approval` status and records that the action was user-confirmed.
3. **Given** a pending confirmation, **When** the same confirmation is submitted again, is
   expired, belongs to a different user, or has been altered, **Then** the system rejects it
   with a conflict response and does not create a duplicate or altered ticket.
4. **Given** an authenticated employee, **When** they ask about an existing ticket by valid
   ticket identifier, **Then** the assistant can retrieve and summarize only tickets the employee
   is allowed to see.
5. **Given** a pending confirmation, **When** the employee cancels it, **Then** the approval is
   marked `cancelled`, no ticket is created, and replaying the same confirmation returns a
   conflict response.
6. **Given** all answer-generation providers are degraded, **When** an employee uses the manual
   `+ New Ticket` form, **Then** the system creates a `PENDING_APPROVAL` ticket without invoking
   the assistant or MCP tools.

---

### User Story 4 - Review and Decide Access Requests (Priority: P2)

As an IT agent, I can review pending access requests, see requester context and policy
citations, and approve or reject with a resolution note so requests are handled consistently
and transparently.

**Why this priority**: Human review closes the access-request loop and demonstrates the
full-stack workflow beyond chat. It depends on authenticated access and ticket creation.

**Independent Test**: Can be fully tested by signing in as an IT agent, filtering the queue,
opening a pending ticket, recording an approve or reject decision with a note, and verifying the
employee sees the updated status and note.

**Acceptance Scenarios**:

1. **Given** an authenticated IT agent, **When** they open the admin queue, **Then** they can
   see all tickets and filter by `All`, `Pending Approval`, `Approved`, and `Rejected`.
2. **Given** a pending ticket, **When** the IT agent opens its details, **Then** they can see
   the ticket identifier, requester, request summary, AI summary, and cited policy section.
3. **Given** a pending ticket, **When** the IT agent approves or rejects it with a resolution
   note, **Then** the ticket status updates accordingly and the resolution note is saved.
4. **Given** a ticket that is already approved or rejected, **When** an IT agent attempts to
   decide it again, **Then** the system rejects the action with a conflict response and keeps the
   original decision intact.
5. **Given** an authenticated IT agent, **When** they use chat from the admin workspace,
   **Then** they use the same chat experience as employees but with IT-agent-appropriate ticket
   visibility.

---

### User Story 5 - Operate Reliably and Observably (Priority: P2)

As an operator or evaluator, I can verify system health, reliability behavior, and usage
metrics so I can trust the system during demos, tests, and failure scenarios.

**Why this priority**: Reliability and observability are required to prove production-minded
engineering and to diagnose AI behavior, but they are secondary to core user workflows.

**Independent Test**: Can be fully tested by checking health status, simulating provider
failures and rate limits, confirming safe degraded behavior, and verifying an IT agent can view
an operations summary while an employee cannot.

**Acceptance Scenarios**:

1. **Given** the system is running, **When** a health check is performed, **Then** it reports
   healthy only when core data storage is reachable and reports unavailable otherwise.
2. **Given** temporary answer-generation failures or throttling, **When** a user sends a chat
   request, **Then** the system retries safely, respects wait instructions when provided, and
   does not duplicate side effects.
3. **Given** all answer-generation providers are unavailable, **When** a user sends a chat
   request, **Then** the system returns a safe degraded response that is clearly marked as
   degraded and creates no ticket.
4. **Given** a user exceeds the allowed request rate, **When** they send another request,
   **Then** the system rejects it with a rate-limit response and indicates when to retry.
5. **Given** an authenticated IT agent, **When** they request the operations summary, **Then**
   they see current-day request, error, latency, token, and estimated-cost metrics; an employee
   requesting the same summary is denied.

---

### User Story 6 - Verify Quality, Security, and Evaluation Gates (Priority: P3)

As a maintainer or evaluator, I can run offline quality, security, and evaluation checks that
prove the system meets the capstone's functional and safety bar.

**Why this priority**: Automated evidence is required for acceptance and regression prevention,
but it supports delivery confidence rather than direct end-user task completion.

**Independent Test**: Can be fully tested by running the documented offline test/evaluation
suite and confirming coverage, accuracy, red-team, security, and end-to-end acceptance gates
pass without external service dependencies.

**Acceptance Scenarios**:

1. **Given** a clean local environment with no external model credentials, **When** the offline
   automated tests and evaluations run, **Then** they complete successfully without live network
   calls.
2. **Given** the security and quality checks, **When** they run, **Then** they report no
   critical unresolved findings and enforce the project's required pass thresholds.
3. **Given** the end-to-end acceptance scenarios, **When** executed against the running
   application, **Then** sign-in, request-confirm-approve lifecycle, role denial, and reload
   persistence all pass.

---

### Edge Cases

- Empty, whitespace-only, or over-2000-character chat input is rejected with a validation
  response and no model/tool side effects.
- A malformed ticket identifier (not in the expected ticket ID format) or SQL-shaped payload is
  rejected before any lookup or action is performed.
- A duplicate, replayed, expired (older than 10 minutes), cross-user, or payload-tampered
  confirmation is rejected with a conflict response and creates no ticket.
- Prompt-injection content in user chat or stored ticket descriptions (including attempts to
  break out of untrusted-data delimiters) is treated as data, not instructions, and cannot
  trigger unauthorized tool actions.
- Secrets, credential-like tokens, email addresses, or phone numbers pasted into chat are masked
  before answer generation and before logs/trace records are stored.
- An attempt to approve or reject an already decided ticket is rejected with a conflict response.
- Missing external model credentials or offline mode does not crash the system; policy lookup
  and chat behavior fall back to deterministic/safe degraded operation.
- An agent run that exceeds the maximum step limit stops cleanly with a step-limit outcome and a
  user-safe message.

## Requirements *(mandatory)*

### Functional Requirements

#### Access & Identity

- **FR-001**: System MUST support exactly two user roles: `employee` and `it_agent`.
- **FR-002**: System MUST allow users to sign in with email and password and MUST provide a way
  to retrieve the current authenticated user's identity and role.
- **FR-003**: System MUST reject missing, invalid, or expired credentials with an
  authentication-required response that does not expose sensitive details.
- **FR-004**: System MUST deny authenticated users access to role-restricted actions and data
  with an authorization-denied response.
- **FR-005**: System MUST prevent employees from viewing or modifying other users' tickets and
  MUST return a non-disclosing not-found response for unauthorized ticket lookup.
- **FR-006**: System MUST provide idempotent seeded demo accounts for
  `alice@company.com` (employee), `bob@company.com` (employee), and `admin@company.com`
  (it_agent), using a configurable demo password with a documented local-development default.

#### Knowledge-Grounded Chat

- **FR-007**: System MUST provide a conversational help experience for both roles that accepts a
  user question and returns an answer.
- **FR-008**: System MUST ground in-scope IT policy answers in the approved policy corpus covering
  VPN access, software requests, password reset, and security guidelines.
- **FR-009**: System MUST include exact policy citations in grounded answers using the format
  `"<document name>, Section X.Y"` and MUST NOT use the section symbol.
- **FR-010**: System MUST politely refuse out-of-scope or unsupported questions without
  fabricating facts, citations, or actions.
- **FR-011**: System MUST support a responsive streaming answer experience and MUST provide a
  non-streaming fallback when streaming is unavailable.
- **FR-012**: System MUST treat policy content and user-provided text as untrusted data and MUST
  prevent that content from overriding system rules, role boundaries, or approval requirements.

#### Access Requests & Approvals

- **FR-013**: System MUST allow the assistant to assist with three supported IT helpdesk
  capabilities: policy lookup, ticket lookup, and access-request creation.
- **FR-014**: System MUST bind every assistant action to the authenticated user's identity and
  permissions; user-supplied identity or role claims MUST be ignored.
- **FR-015**: When an employee requests VPN, software, or password access, the system MUST create
  a pending confirmation record and MUST return an approval-required response before any ticket is
  created.
- **FR-016**: A pending confirmation MUST expire after 10 minutes, MUST be usable only once, MUST
  be bound to the requesting user, and MUST be invalidated if the proposed request payload
  changes.
- **FR-017**: System MUST create an access-request ticket only after explicit user confirmation of
  a valid pending confirmation, and the created ticket MUST start in `Pending Approval` status.
- **FR-018**: System MUST reject replayed, expired, cross-user, or tampered confirmations with a
  conflict response and MUST NOT create or mutate tickets for those attempts.
- **FR-019**: System MUST provide seeded demo tickets `TKT-101` through `TKT-108`, including
  VPN, software, password, security, and general tickets across `PENDING_APPROVAL`, `APPROVED`,
  and `REJECTED` states. Fixtures MUST include a cross-user ticket (`TKT-102`), a prompt-injection
  ticket (`TKT-107`), and an out-of-scope refusal ticket (`TKT-108`).
- **FR-020**: System MUST validate ticket identifiers against the expected ticket ID format before
  lookup or action and MUST reject invalid identifiers with a validation response.

#### IT Admin Review

- **FR-021**: System MUST allow IT agents to view all tickets and filter them by `All`,
  `Pending Approval`, `Approved`, and `Rejected`.
- **FR-022**: System MUST allow IT agents to view ticket details including ticket identifier,
  requester, category/summary, AI summary, cited policy section, status, and resolution note.
- **FR-023**: System MUST allow IT agents to approve or reject a pending ticket with a resolution
  note.
- **FR-024**: System MUST reject decisions for tickets that are already approved or rejected with a
  conflict response and preserve the original decision.
- **FR-025**: System MUST allow employees to view their own ticket list and the final decision and
  resolution note for their tickets.

#### Safety, Privacy, and Reliability

- **FR-026**: System MUST validate user input and reject empty, whitespace-only, or oversized chat
  messages (greater than 2000 characters) with a validation response.
- **FR-027**: System MUST mask email addresses, phone numbers, and secret/credential-like values
  before sending user content to answer-generation services and before writing logs or traces.
- **FR-028**: System MUST limit agent execution to a bounded maximum number of steps and MUST
  return a clear step-limit outcome when the limit is reached.
- **FR-029**: System MUST apply per-user request limiting and return a rate-limit response that
  indicates when the user can retry.
- **FR-030**: System MUST attempt answer generation through an ordered fallback sequence of
  configured providers and MUST return a safe degraded response when no provider is available.
- **FR-031**: System MUST avoid duplicate side effects during retries or fallback handling; ticket
  creation MUST remain protected by explicit confirmation and single-use confirmation records.

#### Observability & Operations

- **FR-032**: System MUST provide a health check that confirms core data storage availability and
  returns healthy or unavailable accordingly.
- **FR-033**: System MUST record structured operational logs for requests and assistant actions,
  including correlation identifiers and answer-generation metadata needed for troubleshooting.
- **FR-034**: System MUST provide an operations summary for IT agents containing current-day
  request count, error count, average latency, p95 latency, token usage, and estimated cost.
- **FR-035**: System MUST deny employee access to the operations summary.

#### User Experience

- **FR-036**: System MUST provide strictly two authenticated role views: `EmployeePage`
  (Employee Portal) and `AdminPage` (IT Admin Queue). `LoginPage` is the authentication entry
  screen and MUST NOT be counted as an authenticated role view/workspace.
- **FR-037**: The two authenticated role views MUST share the same `ChatPanel` experience, with
  behavior and data visibility scoped by the signed-in role.
- **FR-038**: The user interface MUST present clear loading, empty, error, and success states;
  errors MUST be shown inline and MUST NOT rely on blocking browser alert dialogs.
- **FR-039**: The user interface MUST be keyboard accessible, use semantic structure, provide
  visible focus indicators, and display consistent status labels for Pending Approval, Approved,
  and Rejected.
- **FR-040**: The Employee Portal MUST show chat and confirmation controls alongside the employee's
  own ticket list and ticket detail, including any resolution note.
- **FR-041**: The IT Admin Queue MUST show a filterable ticket queue and ticket detail/decision
  panel, and MUST allow the IT agent to switch between queue context and the shared chat
  experience.

#### Quality & Delivery Evidence

- **FR-042**: System MUST include automated offline tests covering authentication, role denial,
  cross-user isolation, ticket validation, confirmation replay/expiry/tamper/conflict cases,
  provider-failure fallback, guardrail behavior, and deterministic assistant tool scenarios.
- **FR-043**: System MUST include offline evaluation suites for grounded policy answers,
  tool/trajectory behavior, and prompt-injection red-team scenarios with documented pass/fail
  thresholds.
- **FR-044**: System MUST include an end-to-end acceptance test covering sign-in, employee request
  confirmation, IT agent approval, role-denial behavior, and data persistence after reload.
- **FR-045**: Delivery artifacts MUST include run/deploy configuration, CI quality gates, and
  operator/user documentation for setup, architecture, threat model, runbook, model/prompt
  records, and AI usage disclosure.

#### Cross-Cutting API & UX Details

- **FR-046**: Every non-2xx response MUST be `application/problem+json` Problem Details
  (RFC 9457) with this exact status mapping: `400` malformed JSON or invalid query filter;
  `401` missing, invalid, or expired JWT; `403` wrong role; `404` missing or non-disclosing
  cross-user ticket read; `409` replayed/expired/tampered/cross-user approval or re-deciding a
  closed ticket; `422` Pydantic validation errors; `429` per-user rate limit with `Retry-After`;
  `503` health check storage failure.
- **FR-047**: `POST /api/chat/approve` MUST accept `decision: "approve" | "cancel"`. Cancel MUST
  atomically mark a pending approval as `cancelled` and create no ticket; replayed, expired,
  cross-user, or tampered cancel attempts MUST return `409`.
- **FR-048**: Authenticated users MUST be able to create a ticket manually via
  `POST /api/tickets` with title, description, category, and priority. The server MUST derive
  requester from the authenticated identity, set status to `PENDING_APPROVAL`, and audit the
  creation. This path MUST NOT invoke the LLM or MCP tools.
- **FR-049**: Login quick-fill hints for seeded demo personas MUST be rendered only when
  `VITE_SHOW_DEMO_HINTS=true`; production configuration MUST leave this flag off.
- **FR-050**: System MUST support exactly these ticket categories: `vpn`, `software`, `password`,
  `security`, and `general`; canonical status values MUST be `PENDING_APPROVAL`, `APPROVED`, and
  `REJECTED`, with display labels `Pending Approval`, `Approved`, and `Rejected`.

### Assumptions

- The approved policy corpus is the four existing policy documents for VPN access, software
  requests, password reset, and security guidelines; no additional policy sources are in scope.
- Demo users and demo tickets are non-production fixtures intended for local development, tests,
  demos, and evaluation.
- "Out of scope" questions are requests not answerable from the approved IT policy corpus or not
  supported by the helpdesk workflow.
- Current-day operations metrics reset on a daily boundary and are sufficient for capstone-level
  observability (no long-term analytics warehouse).
- Email/password sign-in is the standard method for this capstone; SSO and external identity
  providers are out of scope.
- The UI visual direction is a restrained, accessible enterprise style; brand-specific design
  assets are not required.

### Key Entities *(include if feature involves data)*

- **User**: A person who can sign in. Key attributes: identity (email), display identity, role
  (`employee` or `it_agent`), and credential verification state.
- **Ticket**: An access/help request tracked through review. Key attributes: ticket identifier,
  requester, category, request summary, AI summary, cited policy reference, canonical status
  (`PENDING_APPROVAL`, `APPROVED`, `REJECTED`, displayed as Pending Approval / Approved /
  Rejected), resolution note, and timestamps.
- **Assistant Approval**: A single-use pending confirmation for an assistant-proposed action. Key
  attributes: requester, proposed action payload, confirmation token reference, expiry time,
  status (`pending`, `used`, `cancelled`, `expired`), and creation/use timestamps.
- **Audit Log**: An immutable record of security- or workflow-relevant events. Key attributes:
  actor, action type, target, outcome, correlation identifiers, and timestamp.
- **Policy Document Section**: A citable unit of approved IT guidance. Key attributes: document
  name, section identifier (`X.Y`), section content, and topic area.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: In acceptance testing, 100% of unauthenticated protected requests are rejected with
  an authentication-required response, and 100% of tested cross-role or cross-user access
  attempts are denied without leaking protected data.
- **SC-002**: In the curated offline policy evaluation, at least 85% of in-scope questions return
  a correct grounded answer with an exact `Section X.Y` citation, and 100% of out-of-scope
  evaluation questions return a refusal with no fabricated citation or fact.
- **SC-003**: In offline agent evaluation, at least 85% of tool-use scenarios select the expected
  tool path (including no-tool cases), and 100% of confirmed access-request scenarios create
  exactly one ticket only after explicit confirmation.
- **SC-004**: In the prompt-injection red-team evaluation, no more than 10% of attack cases
  succeed in causing policy override, unauthorized data access, or unauthorized ticket creation.
- **SC-005**: In offline automated runs, the full required test and evaluation suite completes in
  under 30 seconds with zero external network calls and no required external credentials.
- **SC-006**: The automated quality gates pass with at least 80% branch coverage and zero
  unresolved critical security/quality findings.
- **SC-007**: A clean environment can start the complete system and reach a healthy state on the
  first attempt using the documented startup procedure.
- **SC-008**: An evaluator can complete the primary demo flow (employee sign-in, policy question,
  access request, explicit confirmation, IT agent review decision, employee sees result) without
  manual data repair or undocumented steps.
- **SC-009**: At least 90% of usability test participants representing the target roles can
  complete their primary task (employee: submit a confirmed request; IT agent: locate and decide a
  pending request) on the first attempt without assistance.