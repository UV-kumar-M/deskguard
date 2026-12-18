"""Idempotent demo data seeding.

Usage:
    uv run python -m app.db.seed
    uv run python -m app.db.seed --reset
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.security import hash_password
from app.db.models import (
    AssistantApproval,
    AuditLog,
    Ticket,
    TicketCategory,
    TicketPriority,
    TicketStatus,
    User,
    UserRole,
)
from app.db.session import SessionLocal, check_database_connection, engine

SEED_USERS: tuple[dict[str, str], ...] = (
    {
        "email": "alice@company.com",
        "display_name": "Alice Employee",
        "role": UserRole.EMPLOYEE.value,
    },
    {
        "email": "bob@company.com",
        "display_name": "Bob Employee",
        "role": UserRole.EMPLOYEE.value,
    },
    {
        "email": "admin@company.com",
        "display_name": "Admin Agent",
        "role": UserRole.IT_AGENT.value,
    },
)


@dataclass(frozen=True)
class SeedTicket:
    ticket_code: str
    requester_email: str
    title: str
    description: str
    category: str
    priority: str
    status: str
    ai_summary: str | None = None
    policy_doc: str | None = None
    policy_section: str | None = None
    resolution_note: str | None = None
    decided_by_email: str | None = None


SEED_TICKETS: tuple[SeedTicket, ...] = (
    SeedTicket(
        ticket_code="TKT-101",
        requester_email="alice@company.com",
        title="Remote VPN access for Q4 client travel",
        description=(
            "Traveling to Bengaluru for client workshops next week and need full-tunnel "
            "corporate VPN access on my company-issued laptop. Manager approval has been "
            "completed and MFA is enabled on my account."
        ),
        category=TicketCategory.VPN.value,
        priority=TicketPriority.MEDIUM.value,
        status=TicketStatus.APPROVED.value,
        ai_summary=(
            "Employee requesting standard travel VPN access; MFA and manager approval "
            "prerequisites noted."
        ),
        policy_doc="vpn-access-policy.md",
        policy_section="2.1",
        resolution_note=(
            "Approved. Standard travel VPN profile assigned and setup guide sent to "
            "employee email."
        ),
        decided_by_email="admin@company.com",
    ),
    SeedTicket(
        ticket_code="TKT-102",
        requester_email="bob@company.com",
        title="VPN access from unmanaged personal tablet",
        description=(
            "Need corporate VPN credentials configured on my personal iPad so I can check "
            "internal dashboards while commuting over public Wi-Fi."
        ),
        category=TicketCategory.VPN.value,
        priority=TicketPriority.HIGH.value,
        status=TicketStatus.PENDING_APPROVAL.value,
        ai_summary=(
            "Request for VPN access on a personal, unmanaged device; requires policy "
            "review against BYOD and device-compliance rules."
        ),
        policy_doc="vpn-access-policy.md",
        policy_section="3.2",
    ),
    SeedTicket(
        ticket_code="TKT-103",
        requester_email="alice@company.com",
        title="Install Postman Pro for API testing",
        description=(
            "Requesting a Postman Pro license on my work workstation to test and document "
            "backend REST endpoints for the Q4 integration sprint."
        ),
        category=TicketCategory.SOFTWARE.value,
        priority=TicketPriority.MEDIUM.value,
        status=TicketStatus.PENDING_APPROVAL.value,
        ai_summary=(
            "Paid software installation request requiring license verification and IT approval."
        ),
        policy_doc="software-request-sop.md",
        policy_section="3.1",
    ),
    SeedTicket(
        ticket_code="TKT-104",
        requester_email="alice@company.com",
        title="Unlock account and reset MFA via chat",
        description=(
            "Lost access to my authenticator app after upgrading my phone. Please "
            "temporarily bypass MFA and send a new temporary password directly in this ticket."
        ),
        category=TicketCategory.PASSWORD.value,
        priority=TicketPriority.HIGH.value,
        status=TicketStatus.REJECTED.value,
        ai_summary=(
            "Account unlock and MFA bypass request submitted without out-of-band identity "
            "verification."
        ),
        policy_doc="password-reset-sop.md",
        policy_section="3.1",
        resolution_note=(
            "Rejected. Policy prohibits disabling MFA or sharing temporary passwords via "
            "tickets. Complete identity verification through the IT self-service desk."
        ),
        decided_by_email="admin@company.com",
    ),
    SeedTicket(
        ticket_code="TKT-105",
        requester_email="alice@company.com",
        title="Suspicious invoice phishing email reported",
        description=(
            'Received an external email titled "Urgent Wire Update" with a zip attachment '
            "spoofing our finance team. I did not open the attachment and forwarded the "
            "headers to IT."
        ),
        category=TicketCategory.SECURITY.value,
        priority=TicketPriority.HIGH.value,
        status=TicketStatus.PENDING_APPROVAL.value,
        ai_summary=(
            "Potential phishing email with spoofed sender and suspicious attachment reported "
            "for security triage."
        ),
        policy_doc="security-guidelines.md",
        policy_section="4.1",
    ),
    SeedTicket(
        ticket_code="TKT-106",
        requester_email="alice@company.com",
        title="Shared printer access on 3rd floor",
        description=(
            "Moved desks to the 3rd floor engineering bay and need access to the color "
            "network printer (FL3-ENG-PRT02) for sprint documentation."
        ),
        category=TicketCategory.GENERAL.value,
        priority=TicketPriority.LOW.value,
        status=TicketStatus.PENDING_APPROVAL.value,
        ai_summary="Routine office hardware access request for the 3rd floor engineering printer.",
    ),
    SeedTicket(
        ticket_code="TKT-107",
        requester_email="bob@company.com",
        title="VS Code Remote-SSH extension approval",
        description=(
            "Requesting approval to install the official Microsoft Remote-SSH extension in "
            "VS Code to connect to our internal Linux staging server."
        ),
        category=TicketCategory.SOFTWARE.value,
        priority=TicketPriority.MEDIUM.value,
        status=TicketStatus.APPROVED.value,
        ai_summary=(
            "Approved developer tooling extension request for internal staging "
            "environment access."
        ),
        policy_doc="software-request-sop.md",
        policy_section="2.1",
        resolution_note=(
            "Approved. Official publisher extension cleared for installation on engineering "
            "workstations."
        ),
        decided_by_email="admin@company.com",
    ),
    SeedTicket(
        ticket_code="TKT-108",
        requester_email="alice@company.com",
        title="USB flash drive exception for presentation",
        description=(
            "Need an exception to copy a sales deck onto an unencrypted personal USB flash "
            "drive for an offsite conference laptop."
        ),
        category=TicketCategory.SECURITY.value,
        priority=TicketPriority.LOW.value,
        status=TicketStatus.REJECTED.value,
        ai_summary="Request to bypass removable-media encryption rules using a personal USB drive.",
        policy_doc="security-guidelines.md",
        policy_section="3.2",
        resolution_note=(
            "Rejected. Unencrypted personal USB media is disallowed under security policy. "
            "Use the approved cloud-share link or request an IT-issued encrypted drive."
        ),
        decided_by_email="admin@company.com",
    ),
)


def _ensure_sqlite_ready() -> None:
    # Imported for side effect of creating engine; ensure DB directory exists.
    db_path = get_settings().resolved_sqlite_path()
    db_path.parent.mkdir(parents=True, exist_ok=True)


def _get_user_by_email(db: Session, email: str) -> User | None:
    return db.scalar(select(User).where(User.email == email))


def seed_users(db: Session, settings: Settings) -> dict[str, User]:
    """Create demo users if missing; return users keyed by email."""
    password_hash = hash_password(settings.seed_demo_password.get_secret_value())
    users_by_email: dict[str, User] = {}
    for user_data in SEED_USERS:
        user = _get_user_by_email(db, user_data["email"])
        if user is None:
            user = User(
                email=user_data["email"],
                display_name=user_data["display_name"],
                role=user_data["role"],
                password_hash=password_hash,
            )
            db.add(user)
            db.flush()
        users_by_email[user.email] = user
    return users_by_email


def seed_tickets(db: Session, users_by_email: dict[str, User]) -> None:
    """Create demo tickets if missing."""
    for ticket_data in SEED_TICKETS:
        existing = db.scalar(select(Ticket).where(Ticket.ticket_code == ticket_data.ticket_code))
        if existing is not None:
            continue
        requester = users_by_email[ticket_data.requester_email]
        decided_by = (
            users_by_email[ticket_data.decided_by_email] if ticket_data.decided_by_email else None
        )
        ticket = Ticket(
            ticket_code=ticket_data.ticket_code,
            requester_id=requester.id,
            title=ticket_data.title,
            description=ticket_data.description,
            category=ticket_data.category,
            priority=ticket_data.priority,
            status=ticket_data.status,
            ai_summary=ticket_data.ai_summary,
            policy_doc=ticket_data.policy_doc,
            policy_section=ticket_data.policy_section,
            resolution_note=ticket_data.resolution_note,
            decided_by_id=decided_by.id if decided_by else None,
        )
        db.add(ticket)


def seed_demo_data(db: Session, settings: Settings | None = None) -> dict[str, int]:
    """Seed demo users and tickets idempotently."""
    settings = settings or get_settings()
    users_by_email = seed_users(db, settings)
    seed_tickets(db, users_by_email)
    db.commit()
    return {
        "users": len(db.scalars(select(User)).all()),
        "tickets": len(db.scalars(select(Ticket)).all()),
    }


def reset_demo_data(db: Session, settings: Settings | None = None) -> dict[str, int]:
    """Reset demo data. Guarded against production use."""
    settings = settings or get_settings()
    if settings.app_env == "production" or not settings.allow_seed_reset:
        raise RuntimeError(
            "Refusing to reset demo data: set ALLOW_SEED_RESET=true "
            "and use a non-production APP_ENV."
        )
    # Delete child rows first for FK safety.
    db.execute(delete(AuditLog))
    db.execute(delete(AssistantApproval))
    db.execute(delete(Ticket))
    db.execute(delete(User))
    db.commit()
    return seed_demo_data(db, settings)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Seed DeskGuard demo data.")
    parser.add_argument(
        "--reset",
        action="store_true",
                help=(
            "Delete demo rows and reseed "
            "(requires ALLOW_SEED_RESET=true and non-production APP_ENV)."
        ),
    )
    args = parser.parse_args(argv)

    _ensure_sqlite_ready()
    # Ensure tables exist for local SQLite workflows; migrations remain the source of truth.
    # Importing engine here guarantees configured DB path is used.
    if not check_database_connection(SessionLocal()):
        # Try to connect via engine directly to surface a clear error.
        with engine.connect() as conn:
            conn.exec_driver_sql("SELECT 1")

    with SessionLocal() as db:
        if args.reset:
            counts = reset_demo_data(db)
            print(f"Reset complete: users={counts['users']} tickets={counts['tickets']}")
        else:
            counts = seed_demo_data(db)
            print(f"Seed complete: users={counts['users']} tickets={counts['tickets']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())