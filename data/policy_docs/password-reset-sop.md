# Password, SSO & MFA Reset Standard Operating Procedure

**Document ID:** SOP-IT-003\
**Version:** 2.0\
**Effective Date:** January 20, 2026\
**Review Cycle:** Semi-Annual\
**Owner:** Identity & Access Management (IAM) Team\
**Applies To:** All Full-Time Employees, Interns, Contractors, and Service Account Owners

---

## Section 1.1 Purpose & Scope

This SOP defines the standards and support procedures for creating, managing, rotating, resetting, and recovering corporate Single Sign-On (SSO) passwords and Multi-Factor Authentication (MFA) credentials. It protects employee identities against credential stuffing, phishing, unauthorized account takeover, and social engineering.

## Section 1.2 Password Complexity Requirements

All corporate SSO passwords must satisfy every rule below:

* **Minimum length:** At least **12 characters** (16+ characters recommended using a passphrase of four random words).
* **Character diversity:** Must contain at least **one uppercase letter** (`A–Z`), **one lowercase letter** (`a–z`), **one numeric digit** (`0–9`), and **one special character** (e.g., `! @ # $ % ^ & * - _`).
* **No common or predictable words:** Must not contain the user's first name, last name, username, company name, or breached/dictionary passwords (screened automatically against known leak lists).
* **Password history:** Cannot reuse any of the **last 5 previous passwords**.

## Section 1.3 Password Rotation & Expiration Rules

* Standard employee and intern SSO passwords must be rotated every **90 calendar days**.
* Automated expiration reminder emails are sent at **14 days**, **7 days**, and **1 day** prior to expiration.
* Passwords for privileged administrative accounts (cloud root/admin, IAM admin, production DB owners) must be rotated every **60 calendar days** and stored inside the approved corporate password vault.
* Never write passwords on sticky notes, plain text desktop files, chat messages, or email drafts.

## Section 2.1 Approved MFA Methods

Every corporate account must have Multi-Factor Authentication (MFA) enabled at all times. Approved MFA methods in order of security preference are:

1. **FIDO2 / WebAuthn Hardware Security Key** (e.g., YubiKey) — mandatory for IT Admins and production engineers.
2. **Time-Based One-Time Password (TOTP) Authenticator App** (e.g., Microsoft Authenticator, Google Authenticator, 1Password OTP).
3. **SSO App Push Notification** with number-matching verification enabled.

**SMS text messages and voice-call OTP codes are deprecated** and may not be used as the primary MFA factor for VPN, GitHub, email, or admin portals due to SIM-swap risks.

## Section 2.2 Backup MFA Registration

During onboarding, every employee should register **two MFA factors** (for example, a mobile authenticator app plus a printed set of single-use emergency recovery codes stored offline in a secure location). Registering a backup factor eliminates lockout downtime when upgrading or replacing a smartphone.

## Section 3.1 Self-Service Password Reset Workflow

Employees who remember or have access to their enrolled MFA device should use the self-service portal without waiting for an IT ticket:

1. Navigate to the corporate SSO sign-in page and click **Forgot Password?**.
2. Enter your corporate email address (`name@company.com`).
3. Approve the MFA verification challenge on your registered authenticator app or hardware key.
4. Set a new password complying with Section 1.2 (minimum 12 characters, all 4 character classes, not among the last 5 passwords).
5. Confirm that active sessions on lost or old browsers are signed out if you suspected any unauthorized access.

Self-service resets take effect immediately across SSO-connected apps; local laptop cached credentials sync the next time the laptop connects to the corporate network or VPN.

## Section 3.2 Lost MFA Device or Phone Upgrade Reset

If an employee upgrades, resets, or loses their smartphone **and** lacks backup recovery codes, self-service reset will not work. The user must submit a `password` ticket through the IT Helpdesk Assistant (or from a colleague/manager-verified escalation if completely locked out of SSO).

To prevent social engineering, IT Admins must complete **live identity verification** before resetting MFA:

1. Confirm employee full name, employee ID, department, and direct manager.
2. Conduct a brief live video verification call (camera on) comparing against the HR directory photo, **or** obtain written confirmation from the employee's listed direct manager via corporate Slack/email.
3. Never accept a screenshot of a badge or a text message from an unknown personal phone number as sole proof of identity.
4. Reset the old MFA factor, issue a temporary **one-time enrollment link valid for 2 hours**, and require immediate re-enrollment of a new MFA factor.

## Section 4.1 Account Lockout Policy

Corporate SSO accounts protect against brute-force guessing using automatic lockout timers:

* **Threshold:** **5 consecutive failed sign-in attempts** within a 15-minute window trigger an automatic account lockout.
* **Lockout duration:** **15 minutes** automatic cooldown. Users do not need to open a ticket if they simply mistyped their password.
* **Repeated lockouts:** If an account locks out **3 or more times within 24 hours**, IT temporarily holds the account to check for stale mobile mail passwords, misconfigured scripts, or external brute-force activity.

Common cause check: After changing your SSO password, immediately update the saved password on your phone's mail app, Slack, and VPN client so background retries do not re-lock your account.

## Section 4.2 Reset SLA Timelines

| Ticket Type | Priority | Target Review & Resolution SLA |
| :--- | :--- | :--- |
| Self-Service Reset (no ticket needed) | N/A | Immediate (< 2 minutes) |
| Locked Out Account (manual unlock request) | `medium` | Within 2 business hours |
| Lost MFA Device / Phone Upgrade | `high` | Within 4 business hours (after ID verification) |
| Suspected Compromised Account / Phishing | `high` (urgent) | Within 30 minutes |

## Section 5.1 Suspected Account Compromise & Phishing Response

If you accidentally clicked a suspicious link, entered your password on an unknown page, received unexpected MFA push notifications ("MFA fatigue"), or noticed unfamiliar logins in your account history:

1. **Deny** any unexpected MFA push prompt immediately—never approve a prompt you did not initiate.
2. **Change your SSO password immediately** via the self-service portal if you still have access.
3. **Raise an urgent (`high` priority) `password` or security ticket** describing what happened, including the time, sender email, or suspicious URL (do **not** forward live malware attachments).
4. **Never share your password, temporary reset token, or 6-digit MFA code with anyone**—including someone claiming to be IT Support, HR, or an executive. Legitimate IT Admins will **never** ask for your current password or OTP code.

## Section 5.2 AI Helpdesk Restrictions on Passwords & Resets

For security compliance, the IT Helpdesk AI Assistant operates strictly under these hard rules:

* The assistant **cannot** directly view, retrieve, generate, or reset any user's password or MFA secret.
* The assistant **must never** ask a user to paste their current password, old password, or MFA code into the chat.
* Any user pasting a secret or token into chat triggers automated output/input redaction (`[REDACTED]`) before model calls and logging.
* MFA resets and manual unlocks always remain **human-verified** by an IT Admin.

## Section 6.1 Service Accounts & Shared Logins

Human employees must never share personal SSO passwords to let teammates cover work during PTO. For automated scripts, CI/CD pipelines, or shared monitoring tools, teams must request a dedicated **non-human service account** using scoped API keys or OAuth tokens rotated every **90 days** and stored in a secrets manager.