"""Synthetic demo-role and stable experiment employee generation."""

from sqlalchemy.orm import Session

from app.experiment import stable_arm
from app.ml.synthetic_text import TEAMS
from app.models import User
from app.security import hash_password

ROLES = ("employee", "triage_agent", "approver", "resolver", "analyst", "admin", "manager")


def create_demo_users(db: Session, password: str) -> dict[str, list[User]]:
    """Create all demo roles, team resolvers, and a 200/50 hashed employee cohort."""

    password_hash = hash_password(password)
    users: list[User] = []
    for role in ROLES:
        users.append(
            User(
                username=f"demo_{role}",
                employee_id=f"DEMO-{role.upper()}",
                display_name=f"Demo {role.replace('_', ' ').title()}",
                role=role,
                team="Network Access" if role == "resolver" else None,
                password_hash=password_hash,
            )
        )
    for username, role_authority in (
        ("demo_approver_network", "network_owner"),
        ("demo_approver_security", "security_owner"),
    ):
        users.append(
            User(
                username=username,
                employee_id=f"DEMO-{username.upper()}",
                display_name=f"Demo {role_authority.replace('_', ' ').title()}",
                role="approver",
                authority=role_authority,
                password_hash=password_hash,
            )
        )
    resolvers: dict[str, User] = {}
    for team in TEAMS:
        suffix = team.lower().replace(" ", "_")
        resolver = User(
            username=f"resolver_{suffix}",
            employee_id=f"RESOLVER-{suffix.upper()}",
            display_name=f"Synthetic {team} Resolver",
            role="resolver",
            team=team,
            password_hash=password_hash,
        )
        resolvers[team] = resolver
        users.append(resolver)
    db.add_all(users)
    db.flush()

    employees_by_arm: dict[str, list[User]] = {"treatment": [], "control": []}
    employee_index = 1
    while len(employees_by_arm["treatment"]) < 200 or len(employees_by_arm["control"]) < 50:
        employee_id = f"SYN-EMP-{employee_index:04d}"
        arm = stable_arm(employee_id)
        target_count = 200 if arm == "treatment" else 50
        if len(employees_by_arm[arm]) < target_count:
            employee = User(
                username=f"employee_{employee_index:04d}",
                employee_id=employee_id,
                display_name=f"Synthetic Employee {employee_index:04d}",
                role="employee",
                password_hash=password_hash,
            )
            employees_by_arm[arm].append(employee)
            db.add(employee)
        employee_index += 1
    db.flush()
    employees_by_arm["resolvers"] = list(resolvers.values())
    return employees_by_arm