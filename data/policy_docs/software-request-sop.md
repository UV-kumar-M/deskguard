# Software Request & License Management SOP

**Document ID:** SOP-IT-002\
**Version:** 1.8\
**Effective Date:** February 1, 2026\
**Review Cycle:** Quarterly\
**Owner:** IT Asset Management & Procurement Team\
**Applies To:** All Full-Time Employees, Interns, and Approved Contractors

---

## Section 1.1 Purpose & Scope

This Standard Operating Procedure (SOP) governs the evaluation, request, approval, provisioning, renewal, and reclamation of software applications, developer tools, browser extensions, and SaaS licenses across the company. It ensures consistent security vetting, license compliance, cost control, and rapid onboarding while enforcing a mandatory human-in-the-loop approval gate for paid or privileged software.

## Section 1.2 Pre-Approved Free Software Catalog

Standard open-source and company-wide productivity tools are pre-approved for all employees and interns. Users do **not** need to raise an IT Helpdesk ticket to install software listed below; they may install it directly from the internal **Software Center**:

* **Code Editors & IDEs:** Visual Studio Code (with approved extensions only), Vim, Neovim.
* **Languages & Runtimes:** Python 3.11/3.12, Node.js LTS, OpenJDK 21, Go (latest stable).
* **Version Control & CLI:** Git, GitHub CLI (`gh`), curl, jq, Postman Free (local offline collections only).
* **Container & Build Tools:** Docker Desktop (covered under company educational/small-team check; see Section 2.1 for enterprise license requests), GNU Make, `uv`.
* **Communication & Office:** Slack, Zoom, Google Chrome (managed profile), Mozilla Firefox ESR, LibreOffice.

Installing software directly from random web download sites, torrent trackers, or unverified GitHub releases is not permitted—even when the software title appears on the pre-approved list. Always pull installers from Software Center.

## Section 2.1 Paid & Commercial Software Tiers

Software requiring a paid seat, enterprise subscription, API credit allocation, or elevated system privileges falls into three controlled tiers:

* **Tier 1 (Standard Paid Productivity — up to \$30/user/month):** Includes tools such as Figma Pro, Notion Plus, Grammarly Business, Miro Starter, and Postman Team. Requires IT Admin review and team-lead confirmation.
* **Tier 2 (Engineering & Analytics Licenses — \$31 to \$150/user/month):** Includes JetBrains All Products Pack / PyCharm Pro, DataGrip, Tableau Creator, Docker Business, and specialized CAD/simulation tools. Requires IT Admin review, cost-center code, and documented project need.
* **Tier 3 (Enterprise / Privileged / High-Cost — over \$150/user/month or accessing production data):** Includes cloud admin consoles, security scanners, BI admin seats, and paid AI API tiers with external data access. Requires IT Admin approval, Security Review sign-off, and Finance budget approval.

## Section 2.2 Evaluation & Trial Software

Before purchasing a full annual license, requesters asking for Tier 2 or Tier 3 software should request a **14-day evaluation trial** where available. Trial installations must still be submitted as a `software` ticket so IT can verify vendor terms of service and ensure no sensitive corporate data is uploaded to an unvetted trial environment.

## Section 3.1 Required Ticket Information

Every paid or restricted software request submitted through the IT Helpdesk Assistant must include the following structured fields before the IT Admin can evaluate it:

* **Software Name & Version/Edition** (e.g., `Figma Pro — Editor Seat`, `PyCharm Pro 2026.x`).
* **Category:** `software`.
* **Priority:** `low` (nice-to-have / planning), `medium` (active sprint work), or `high` (deadline or production-blocking).
* **Business Justification:** A concise explanation of the task, project, or deliverable requiring the tool—and why free alternatives from Section 1.2 do not suffice.
* **Duration:** `project-based` (with end date), `quarterly`, or `annual`.
* **Cost Center / Manager Name:** Required for Tier 2 and Tier 3 requests.

Incomplete requests missing business justification or specifying prohibited tools will be rejected or returned for clarification.

## Section 3.2 Free Alternatives Check

To control unnecessary SaaS spend, employees should consider pre-approved alternatives before requesting paid seats:

* Requesting **Sublime Text** or **Cursor Pro** for basic code editing → evaluate **VS Code** first (free in Software Center).
* Requesting **Figma Pro Editor** solely to view or leave comments on designs → use a free **Figma Viewer** account (no paid seat required).
* Requesting **Postman Team** for personal API testing → use **Postman Free** or **Bruno / Thunder Client** locally.
* Requesting **Lucidchart Pro** for occasional flowcharts → use **Excalidraw** or **Draw.io** (free).

## Section 4.1 Approval Workflow & Human-in-the-Loop Rule

The IT Helpdesk AI Assistant can look up catalog status, recommend free alternatives, verify SOP requirements, and draft a `PENDING_APPROVAL` ticket after explicit user confirmation. **The AI Assistant can never approve a software license, issue a license key, or trigger billing.**

Once confirmed by the employee, the ticket enters the IT Admin queue with status `PENDING_APPROVAL`:

1. IT Admin checks whether an unused seat is already available in the company license pool.
2. IT Admin verifies business justification, free-alternative eligibility, and vendor security approval status.
3. IT Admin clicks **Approve** (provisioning instructions added in the resolution note) or **Reject** (citing the exact SOP section reason).

## Section 4.2 Review & Provisioning SLA Matrix

| Request Type | Target Review SLA | Provisioning Time After Approval |
| :--- | :--- | :--- |
| Standard Free Software (troubleshooting/missing from catalog) | 1 business day | Same day |
| Tier 1 Paid License (`low` / `medium` priority) | 1 business day | Within 4 business hours |
| Tier 2 Engineering License (`medium` priority) | 2 business days | Within 1 business day |
| Urgent / Production-Blocking License (`high` priority) | 4 business hours | Within 2 business hours |
| New Unvetted Vendor (Security Review required) | 5–10 business days | After security sign-off |

## Section 5.1 Prohibited & Unauthorized Software

The following categories of software are strictly prohibited on all company-issued devices and corporate cloud workstations:

* **Pirated, cracked, nulled, or license-bypassed software** (including unofficial activation scripts or shared personal keys).
* **Peer-to-peer (P2P) torrent clients** and unauthorized file-sharing apps.
* **Cryptocurrency miners, proxy tunnels, and unauthorized remote-access tools** (e.g., unapproved TeamViewer, AnyDesk, or Ngrok tunnels exposing internal ports).
* **Unverified third-party browser extensions** requesting broad permissions (`read and change all data on all websites`) unless explicitly listed on the IT Approved Extensions list.
* **Unapproved personal cloud sync clients** configured to back up corporate source code or documents to personal Google Drive, Dropbox, or iCloud accounts.

Using prohibited software may result in immediate remote isolation of the endpoint and formal HR/Security escalation.

## Section 5.2 Open-Source Licensing Guidelines

When incorporating open-source libraries into company software products or client deliverables, developers should prefer permissive licenses (**MIT**, **Apache 2.0**, **BSD-2/3-Clause**, **ISC**). Copyleft licenses (**GPLv3**, **AGPLv3**) require legal/engineering-lead review before being bundled into distributed or hosted commercial products.

## Section 6.1 License Inactivity & Reclamation

To prevent wasted spend, IT performs monthly automated seat-usage audits across major SaaS platforms:

* Paid seats showing **no login or active usage for 45 consecutive days** trigger an automated reminder email to the assignee.
* If no response or usage is recorded within **7 calendar days** after the reminder, the license is reclaimed and returned to the shared pool.
* Users who later need the tool again may raise a fresh `software` ticket; reclaimed seats can typically be re-assigned within **1 business day**.

## Section 6.2 Role Changes, Renewals & Offboarding

When an employee transfers teams or an intern completes their internship, team-specific Tier 1–3 licenses do not automatically carry over. All paid seats are reclaimed during offboarding, and local license files must be removed before the device is re-imaged.