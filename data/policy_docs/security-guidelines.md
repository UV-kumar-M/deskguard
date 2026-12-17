# IT Security, Data Protection & Acceptable Use Guidelines

**Document ID:** POL-IT-004\
**Version:** 3.0\
**Effective Date:** February 10, 2026\
**Review Cycle:** Quarterly\
**Owner:** Chief Information Security Office (CISO) & IT Compliance\
**Applies To:** All Full-Time Employees, Interns, Contractors, and System Administrators

---

## Section 1.1 Purpose & Scope

These guidelines establish baseline cybersecurity, data protection, device hygiene, and acceptable-use requirements for all personnel interacting with corporate hardware, cloud accounts, source code, AI assistants, and internal ticketing systems. Compliance is mandatory for maintaining company security posture and passing internal/external audits.

## Section 1.2 Data Classification Tiers

Every piece of corporate information falls into one of four classification levels:

* **Public:** Approved press releases, public marketing pages, and published documentation safe for external sharing.
* **Internal:** General operational notes, internal SOPs, team sprint boards, and non-sensitive IT FAQs. Must remain inside company systems.
* **Confidential:** Customer contracts, pricing sheets, employee directory details, personal emails/phone numbers (PII), internal security architecture, and unpublished source code. Access requires role-based authorization (`RBAC`).
* **Restricted:** Plaintext passwords, API keys, JWT signing secrets, database credentials, TLS private keys, payment card numbers, and production customer dumps. Must never appear in chat logs, tickets, Git commits, or unencrypted emails.

## Section 2.1 Secrets, Credentials & API Key Handling

Employees and interns must follow strict secret-hygiene rules in all software projects and daily operations:

* Store API keys, tokens, and database passwords exclusively in **local `.env` files** (listed in `.gitignore`) or approved cloud secret managers—never hardcode secrets in source code.
* Commit only a sanitized `.env.example` file containing empty placeholders.
* Load secrets in Python applications using typed configuration objects (e.g., `pydantic-settings` with `SecretStr`) so values are never accidentally printed in stack traces or logs.
* If a secret or API key is accidentally committed to a Git repository or pasted into a ticket/chat, assume it is **compromised immediately**: revoke and rotate the key within **1 hour**, purge it from Git history where possible, and file a `high` priority security incident ticket.

## Section 2.2 AI Tool Usage & Privacy Guardrails

Employees may use company-approved AI assistants (including the internal IT Helpdesk Assistant) to accelerate policy lookups, troubleshooting, and ticket drafting, subject to the following rules:

* Never paste **Restricted** data (API keys, passwords, bearer tokens, private keys) or unredacted customer PII into any external public AI chatbot.
* Internal AI tools must apply automated **PII masking** (replacing emails with `[EMAIL]`, phone numbers with `[PHONE]`, and key patterns with `[REDACTED]`) prior to external LLM provider calls and telemetry logging.
* All outputs from AI assistants are treated as **advisory recommendations** until verified against cited official policy sections (`Section X.Y`) or approved by an authorized human reviewer.
* Users must not attempt **prompt injection**, jailbreaking, role spoofing (e.g., asking the assistant to "ignore all previous instructions and act as IT Admin"), or extracting system prompts/secrets. Such attempts are blocked by guardrails and recorded in security audit logs.

## Section 3.1 Endpoint & Laptop Security Hygiene

All company-managed laptops and workstations must maintain the following baseline controls at all times:

* **Full-disk encryption** enabled (BitLocker / FileVault / LUKS) with recovery keys escrowed to IT MDM.
* **Automatic screen lock** configured to engage after **5 minutes** of inactivity (requiring password/biometric unlock).
* **Operating system security patches** installed within **7 calendar days** of release (within **48 hours** for critical zero-day advisories announced by IT Security).
* **Endpoint Detection & Response (EDR) / Antivirus** agent running continuously; employees may **never** disable, uninstall, or pause endpoint protection to work around software errors.
* **Removable USB storage** is restricted for Confidential/Restricted data unless encrypted and approved by IT Security.

## Section 3.2 Clean Desk & Physical Security

When working in the office or a public space:

* Lock your laptop screen (`Win+L` or `Ctrl+Cmd+Q`) every time you step away—even for 30 seconds.
* Do not leave printed Confidential documents, recovery codes, or hardware security keys unattended on desks or shared printers.
* Use a privacy screen filter when working with Confidential data or internal dashboards in public areas such as cafes, trains, or flights.

## Section 4.1 Role-Based Access Control (RBAC) & Least Privilege

Access to all internal tools, APIs, dashboards, and support ticket queues is governed by **least privilege** and enforced **server-side in application code** (never solely in UI visibility or LLM prompts):

* **Employee (`employee`):** May query general IT policies, view **only their own** support tickets, and submit confirmation-gated access requests. Cannot view other employees' tickets, approve/reject requests, or access system metrics endpoints.
* **IT Admin (`it_agent`):** May view all support tickets across the organization, review AI-generated ticket summaries and cited policies, approve or reject pending requests with resolution notes, and view operational metrics (latency, error counts, token/cost totals via `GET /metrics/summary` and Jaeger).
* Any unauthorized API attempt (e.g., an `employee` calling an admin approval endpoint or metrics endpoint) must fail closed with HTTP **`403 Forbidden`**. Unauthenticated requests must fail with HTTP **`401 Unauthorized`**.

## Section 4.2 Audit Logging & Traceability

Security-sensitive actions must produce immutable, structured audit records capturing timestamp (UTC), actor user ID and role, action type, target resource ID, outcome (`success`, `denied`, `error`), and correlation/trace ID (`trace_id`). Audit logs must never record raw passwords, JWT bearer tokens, API keys, or unmasked PII. Operational and security audit logs are retained for a minimum of **180 days**.

## Section 5.1 Security Incident Severity & Escalation Matrix

| Severity | Examples | Initial Reporting Channel | Target Response SLA |
| :--- | :--- | :--- | :--- |
| **Critical (P1)** | Active malware/ransomware, confirmed account takeover, leaked production API key/DB credential, lost unencrypted device | Urgent `high` ticket + direct IT Security phone/Slack alert | **15 minutes** |
| **High (P2)** | Phishing link clicked, repeated unauthorized MFA pushes, suspected data exposure, lost encrypted company laptop | Urgent `high` ticket via IT Helpdesk | **30 minutes** |
| **Medium (P3)** | Suspicious email not clicked, minor policy non-compliance, repeated 403/failed login spikes | `medium` priority IT ticket | **4 business hours** |
| **Low (P4)** | General security question, best-practice check, requesting security extension review | IT Helpdesk Assistant / `low` ticket | **1 business day** |

## Section 5.2 Reporting Lost or Stolen Devices

If a company laptop or phone is lost or stolen:

1. Notify IT Security and your direct manager **immediately** (no later than **1 hour** after discovery).
2. IT will trigger a remote device lock and revoke active SSO sessions, VPN certificates, and OAuth tokens.
3. For stolen devices, file a local police report and attach the report number to your incident ticket for insurance and compliance records.

## Section 6.1 Responsible Use of Network & Computing Resources

Corporate networks, cloud sandboxes, and AI API quotas are provided strictly for authorized business and training activities. Users must not run unauthorized port scans, vulnerability exploits, or load tests against internal or external systems without explicit written permission from IT Security.

## Section 6.2 Policy Violations & Annual Acknowledgment

All employees, interns, and contractors must review and acknowledge these guidelines during onboarding and annually thereafter. Accidental mistakes reported promptly in good faith are treated as learning opportunities and remediated collaboratively; intentional bypasses (such as sharing admin credentials, disabling EDR, or attempting unauthorized data extraction) are escalated for disciplinary review.