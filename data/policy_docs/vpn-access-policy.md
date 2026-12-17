# Enterprise VPN & Remote Network Access Policy

**Document ID:** POL-IT-001\
**Version:** 2.1\
**Effective Date:** January 15, 2026\
**Review Cycle:** Semi-Annual\
**Owner:** IT Infrastructure & Network Security Team\
**Applies To:** All Full-Time Employees, Interns, and Approved Contractors

---

## Section 1.1 Purpose & Scope

This policy defines the mandatory requirements for accessing internal corporate systems, staging environments, private Git repositories, internal APIs, and administrative dashboards from outside the physical office network. All remote network connections must pass through the company-managed Virtual Private Network (VPN) to protect confidentiality, integrity, and auditability of corporate traffic.

This policy applies to all full-time employees, part-time staff, paid interns, and vetted third-party contractors working remotely, from client sites, while traveling, or over external networks. Accessing internal non-public resources without an active corporate VPN tunnel is strictly prohibited.

## Section 1.2 Eligibility & Prerequisites

To be eligible for corporate VPN access, a requester must satisfy all of the following conditions before submitting an access ticket:

* Hold an active company Single Sign-On (SSO) identity account in good standing.
* Use a company-issued, MDM-enrolled laptop running an approved operating system (Windows 11, macOS 14+, or Ubuntu 22.04/24.04 LTS).
* Have full-disk encryption (BitLocker, FileVault, or LUKS) enabled and verified by endpoint management.
* Have Multi-Factor Authentication (MFA) enrolled via an approved hardware key or authenticator app (SMS-only MFA is not permitted for VPN logins).
* Complete the annual Security Awareness Training module within the past 12 months.

Contractors and interns must additionally have an active project end date recorded in HR records. VPN access for contractors and interns is automatically scoped to expire no later than their contract end date.

## Section 2.1 Approved VPN Client & Installation

The sole approved VPN client for corporate remote access is the **WireGuard Enterprise Client** (distributed via the internal Software Center as package `wg-corp-client`). Legacy OpenVPN profiles, browser-based VPN extensions, and third-party commercial VPN services (such as consumer privacy VPNs) are not permitted for connecting to corporate infrastructure.

Installation steps:

1. Open the internal **Software Center** application on your managed laptop.
2. Search for **WireGuard Enterprise Client** (`wg-corp-client`) and click **Install**.
3. Sign in using your corporate SSO email address and complete the MFA push or TOTP challenge.
4. Select the gateway nearest to your physical region (`IN-HYD-01`, `US-EAST-01`, or `EU-WEST-01`).
5. Confirm that the status indicator turns green and displays **Connected (Encrypted Tunnel)**.

## Section 2.2 Authentication & Session Timeouts

Every VPN session requires interactive SSO authentication paired with MFA. Persistent saved passwords and shared team VPN accounts are strictly forbidden. Each VPN configuration profile is cryptographically bound to a single user identity and device certificate.

Session lifetime rules:

* **Standard VPN sessions** remain active for a maximum of **12 hours** before requiring full SSO and MFA re-authentication.
* **Idle VPN tunnels** automatically disconnect after **45 minutes** of zero network activity.
* **Elevated / Admin VPN sessions** expire automatically after **4 hours** and cannot be renewed without re-verifying MFA.

## Section 3.1 Standard VPN Access Tier

Standard VPN access grants reachability to routine internal productivity and engineering resources, including the internal wiki, staging web applications, CI/CD dashboards, Jira/ticketing portals, and read-only development databases. Standard VPN access does **not** permit direct SSH, RDP, or administrative write access to production networks or customer-data clusters.

Standard VPN access is provisioned only after a requester submits a `vpn` ticket through the IT Helpdesk Assistant and an **IT Admin** reviews and approves the request. Typical review SLA for standard VPN access is **1 business day** (8 business hours).

## Section 3.2 Elevated / Admin VPN Access Tier

Elevated (Admin) VPN access grants tightly scoped reachability to production bastion hosts, cloud VPC management subnets, and database administration endpoints. Because elevated access introduces higher security risk, all of the following requirements apply:

* A separate `vpn` ticket marked as **Admin / Elevated VPN** must be submitted.
* The ticket must state the exact **target environment or subnet**, **business justification**, **project owner/manager**, and **requested duration**.
* Maximum grant duration for Elevated VPN access is **30 calendar days** per approval. Renewals require a fresh ticket and renewed justification.
* Emergency break-glass Admin VPN requests are reviewed within **2 business hours** during on-call coverage; routine requests are reviewed within **1 business day**.
* The AI Helpdesk Assistant may collect request details, cite policy, and draft a `PENDING_APPROVAL` ticket, but **cannot** approve or auto-provision Standard or Admin VPN access under any circumstance.

## Section 3.3 Access Request Review Criteria

When reviewing a pending VPN ticket, the IT Admin verifies:

1. Active employment or contractor status and device compliance.
2. Presence of a clear business justification (vague notes such as "need access" or "testing" must be rejected or returned for clarification).
3. Alignment with least-privilege rules (requesting Admin VPN when Standard VPN suffices is grounds for rejection or downgrade).
4. Valid duration (Admin VPN requests exceeding 30 days are rejected with a citation to Section 3.2).

## Section 4.1 Public Wi-Fi & Travel Security

Employees working from hotels, cafes, airports, co-working spaces, or conference venues must activate the corporate VPN **before** opening internal web apps, email clients, Git repositories, or cloud consoles. Never disable the VPN tunnel simply to speed up a download or bypass a captive portal without disconnecting from internal applications first.

When traveling internationally to higher-risk regions, employees must notify the IT Helpdesk at least **3 business days** prior to departure so regional gateway access rules and temporary travel flags can be applied to prevent false-positive account lockouts.

## Section 4.2 Split Tunneling & Unmanaged Devices

Split tunneling (routing part of your traffic outside the encrypted VPN while connected to internal corporate networks) is **disabled by default** and prohibited on all Admin VPN profiles. Employees may not modify local routing tables, DNS settings, or firewall rules to bypass corporate tunnel enforcement.

Personal, family, or unmanaged devices (including personal laptops, tablets, or jailbroken/rooted mobile phones) are **never permitted** to connect to the corporate VPN or access production resources. If a company laptop is damaged or lost while remote, the user must request a loaner device through the IT Helpdesk rather than installing the VPN on a personal computer.

## Section 5.1 Troubleshooting Common VPN Issues

Before raising a VPN support ticket, users should run these basic checks:

* **Frequent disconnects on home/hotel Wi-Fi:** Switch from 2.4 GHz to 5 GHz Wi-Fi or wired Ethernet, confirm your system clock is synced via NTP, and toggle the gateway to the nearest region.
* **Connected but internal sites fail to load:** Disconnect and reconnect to refresh corporate DNS settings, clear browser DNS cache, and confirm that no local proxy or browser VPN extension is active.
* **MFA push rejected or timed out:** Verify phone network connectivity and device time accuracy, or enter the 6-digit TOTP code manually from your authenticator app.
* **Certificate expired error:** Open Software Center and run **Refresh Device Certificate**, then restart WireGuard Enterprise Client.

If the issue persists after completing these checks, submit a `vpn` ticket noting your gateway region, operating system, error message, and timestamp of the last failed attempt.

## Section 5.2 Access Revocation & Offboarding

VPN access is revoked immediately upon employee termination, contractor offboarding, or discovery of a security policy violation (such as sharing credentials or attempting to bypass device compliance). Inactive Standard VPN profiles that show **zero successful logins for 60 consecutive days** are automatically suspended; users must submit a new access ticket to restore them.

## Section 6.1 Logging, Monitoring & Privacy

The corporate VPN records connection metadata for security auditing and troubleshooting, including username, device ID, gateway region, connection start/end time, assigned internal IP address, and authentication result. The VPN does **not** perform keystroke logging or inspect personal banking passwords. All audit logs are retained for **180 days** in encrypted storage accessible only to authorized Security and IT Admin personnel.

## Section 6.2 Policy Exceptions & Governance

Temporary exceptions to any rule in this policy require written approval from both the IT Security Lead and the requester's department head, documented with a risk mitigation plan and an expiration date not exceeding **30 days**. Verbal approvals are invalid.