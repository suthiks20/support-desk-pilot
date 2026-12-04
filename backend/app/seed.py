"""Generate a reproducible synthetic demo dataset with ``python -m app.seed``."""

import random
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import Base, SessionLocal, engine
from app.experiment import stable_arm
from app.models import Ticket, User
from app.security import hash_password

TEAMS = (
    "Network Access",
    "Identity and Access",
    "Endpoint Support",
    "Software Packaging",
    "Security Operations",
    "HR Systems",
    "Finance Apps",
)
ROLES = ("employee", "triage_agent", "approver", "resolver", "analyst", "admin")
NEEDS = (
    "connect to the company VPN",
    "restore access to a work application",
    "set up a replacement laptop",
    "install an approved software package",
    "check an account security alert",
    "fix an HR portal issue",
    "resolve a finance app error",
)
IMPACTS = (
    "I cannot reach the internal site",
    "the issue affects only my account",
    "several people on my team are affected",
    "it started after this morning's update",
    "the request is unclear and I may have picked the wrong category",
)
VARIATIONS = ("please advise", "this is time-sensitive", "I can still do other work", "it happens intermittently")


def populate_database(db: Session, demo_password: str, ticket_count: int = 3000) -> None:
    """Insert demo users and varied synthetic tickets into an empty database."""

    if db.query(User).first():
        raise RuntimeError("Database already contains users; refusing to overwrite seeded or live data")
    password_hash_value = hash_password(demo_password)
    users: list[User] = []
    for role in ROLES:
        users.append(
            User(
                username=f"demo_{role}",
                employee_id=f"DEMO-{role.upper()}",
                display_name=f"Demo {role.replace('_', ' ').title()}",
                role=role,
                team="Network Access" if role == "resolver" else None,
                password_hash=password_hash_value,
            )
        )
    for team in TEAMS:
        suffix = team.lower().replace(" ", "_")
        users.append(
            User(
                username=f"resolver_{suffix}",
                employee_id=f"RESOLVER-{suffix.upper()}",
                display_name=f"Synthetic {team} Resolver",
                role="resolver",
                team=team,
                password_hash=password_hash_value,
            )
        )
    for index in range(250):
        employee_id = f"SYN-EMP-{index + 1:04d}"
        users.append(
            User(
                username=f"employee_{index + 1:04d}",
                employee_id=employee_id,
                display_name=f"Synthetic Employee {index + 1:04d}",
                role="employee",
                password_hash=password_hash_value,
            )
        )
    db.add_all(users)
    db.flush()
    employees = [user for user in users if user.username.startswith("employee_")]

    randomizer = random.Random(20261204)
    now = datetime.now(timezone.utc)
    tickets: list[Ticket] = []
    for index in range(ticket_count):
        team_index = index % len(TEAMS)
        team = TEAMS[team_index]
        first_team_index = (team_index + (1 if index % 9 == 0 else 0)) % len(TEAMS)
        created_at = now - timedelta(
            days=randomizer.randint(0, 89),
            hours=randomizer.randint(0, 23),
            minutes=randomizer.randint(0, 59),
        )
        resolution_hours = round(randomizer.uniform(0.4, 45.0), 2)
        closed_at = created_at + timedelta(hours=resolution_hours)
        employee = employees[index % len(employees)]
        need = NEEDS[team_index]
        impact = randomizer.choice(IMPACTS)
        description = f"I need to {need}. {impact}. {randomizer.choice(VARIATIONS)}."
        tickets.append(
            Ticket(
                employee_user_id=employee.id,
                category="VPN access" if team_index == 0 else "Other / unclear",
                title=f"{need.capitalize()} - synthetic request {index + 1:04d}",
                description=description,
                need_answer=need,
                affected_answer=impact,
                blocked_answer="yes" if index % 4 == 0 else "no",
                experiment_arm=stable_arm(employee.employee_id or ""),
                status="closed",
                resolving_team=team,
                first_resolver_team=TEAMS[first_team_index],
                closing_team=team,
                resolution_code="synthetic_resolved",
                created_at=created_at,
                updated_at=closed_at,
                closed_at=closed_at,
                synthetic=True,
            )
        )
        if len(tickets) == 250:
            db.add_all(tickets)
            db.flush()
            tickets.clear()
    if tickets:
        db.add_all(tickets)
    db.commit()


def main() -> None:
    """Create tables and seed a fresh database using environment config."""

    configured_password = get_settings().demo_password
    if configured_password is None:
        raise SystemExit("Set SUPPORT_DESK_DEMO_PASSWORD before seeding the demo database")
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        populate_database(db, configured_password.get_secret_value())
        from app.classifier import train_classifier

        trained_count = train_classifier(db)
    print("Seeded 3,000 synthetic tickets and role-based demo users.")
    if trained_count:
        print(f"Trained synthetic-only team classifier with {trained_count} tickets.")


if __name__ == "__main__":
    main()