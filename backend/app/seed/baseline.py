"""Deck-aligned synthetic baseline data with equal treatment/control outcomes."""

import random
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import Base, SessionLocal, engine, upgrade_sqlite_schema
from app.ml.synthetic_text import OTHER_TEAM_WEIGHTS, TEAMS, VPN_TEAM_WEIGHTS, generate_synthetic_request
from app.models import ApprovalRequest, AssignmentHistory, IntakeEvent, Ticket, User
from app.routing import get_confidence_thresholds, initialize_routing_settings
from app.seed.users import create_demo_users

DEFAULT_TICKET_COUNT = 3500
ARM_NAMES = ("treatment", "control")
LEGACY_TEAM = {"Other / unclear": "Endpoint Support", "VPN access": "Network Access"}
MEAN_HOURS = {"Other / unclear": 26.0, "VPN access": 20.0}
MISROUTE_RATE = {"Other / unclear": 0.46, "VPN access": 0.32}
ACCESS_SHARE_OF_VPN = 0.457
def _resolution_durations(count: int, target_mean: float, randomizer: random.Random) -> list[float]:
    """Generate a lognormal-tail duration vector with an exact target mean."""

    if not count:
        return []
    minimum_hours = 6.0
    raw = [randomizer.lognormvariate(0.0, 0.65) for _ in range(count)]
    scale = (target_mean - minimum_hours) * count / sum(raw)
    durations = [minimum_hours + value * scale for value in raw]
    randomizer.shuffle(durations)
    return durations


def _category_counts(ticket_count: int) -> dict[str, dict[str, int]]:
    """Allocate approximately 80/20 arms and the deck's 54/46 category mix."""

    treatment_count = round(ticket_count * 0.8)
    control_count = ticket_count - treatment_count
    other_count = round(ticket_count * (1900 / DEFAULT_TICKET_COUNT))
    treatment_other = round(other_count * treatment_count / ticket_count)
    control_other = other_count - treatment_other
    return {
        "treatment": {
            "Other / unclear": treatment_other,
            "VPN access": treatment_count - treatment_other,
        },
        "control": {
            "Other / unclear": control_other,
            "VPN access": control_count - control_other,
        },
    }


def _true_team_for_ticket(category: str, misrouted: bool, randomizer: random.Random) -> str:
    """Choose fixed-by team conditional on the target category misroute rate."""

    assigned = LEGACY_TEAM[category]
    if not misrouted:
        return assigned
    weights = OTHER_TEAM_WEIGHTS if category == "Other / unclear" else VPN_TEAM_WEIGHTS
    candidates = [(team, weight) for team, weight in zip(TEAMS, weights, strict=True) if team != assigned]
    return randomizer.choices([team for team, _ in candidates], [weight for _, weight in candidates], k=1)[0]


def _seed_tickets(
    db: Session,
    employees_by_arm: dict[str, list[User]],
    ticket_count: int,
    randomizer: random.Random,
    now: datetime,
) -> list[Ticket]:
    """Create baseline tickets with assignment, approval, intake, repeat, CSAT, and reopen data."""

    counts = _category_counts(ticket_count)
    approver = db.query(User).filter(User.username == "demo_approver").one()
    resolver_by_team = {user.team: user for user in employees_by_arm["resolvers"]}
    previous_ticket: dict[int, Ticket] = {}
    all_tickets: list[Ticket] = []
    ticket_number = 0

    for arm in ARM_NAMES:
        arm_tickets: list[Ticket] = []
        for category in ("Other / unclear", "VPN access"):
            count = counts[arm][category]
            misroute_count = round(count * MISROUTE_RATE[category])
            access_count = round(count * ACCESS_SHARE_OF_VPN) if category == "VPN access" else 0
            misroute_flags = [True] * misroute_count + [False] * (count - misroute_count)
            access_flags = [True] * access_count + [False] * (count - access_count)
            randomizer.shuffle(misroute_flags)
            randomizer.shuffle(access_flags)
            durations = _resolution_durations(count, MEAN_HOURS[category], randomizer)

            for item_index in range(count):
                ticket_number += 1
                employee = employees_by_arm[arm][(ticket_number - 1) % len(employees_by_arm[arm])]
                assigned_team = LEGACY_TEAM[category]
                fixed_team = _true_team_for_ticket(category, misroute_flags[item_index], randomizer)
                title_category, text_team, title, need, affected, description = generate_synthetic_request(
                    randomizer,
                    category=category,
                    true_team=fixed_team,
                )
                assert title_category == category and text_team == fixed_team
                created_at = now - timedelta(minutes=randomizer.randint(0, 180 * 24 * 60))
                resolution_hours = durations[item_index]
                closed_at = created_at + timedelta(hours=resolution_hours)
                first_wait_hours = randomizer.uniform(0.25, 1.0)
                first_assigned_at = created_at + timedelta(hours=first_wait_hours)
                wrong_queue_hours = randomizer.uniform(0.5, 2.5) if misroute_flags[item_index] else 0.0
                handoff_at = first_assigned_at + timedelta(hours=wrong_queue_hours)
                idle_hours = min(randomizer.uniform(0.5, 3.0), max(0.25, resolution_hours - first_wait_hours - wrong_queue_hours - 1.0))
                started_at = handoff_at + timedelta(hours=idle_hours)
                has_access_request = access_flags[item_index]
                approval_wait = min(randomizer.uniform(2.0, 5.0), max(1.0, resolution_hours / 3)) if has_access_request else 0.0
                approval_requested_at = created_at if has_access_request and arm == "treatment" else started_at if has_access_request else None
                approval_decided_at = approval_requested_at + timedelta(hours=approval_wait) if approval_requested_at else None
                intake_minutes = randomizer.uniform(2.0, 8.0) if arm == "treatment" else randomizer.uniform(0.2, 1.0)

                ticket = Ticket(
                    employee_user_id=employee.id,
                    category=category,
                    title=f"{title} - baseline {ticket_number:04d}",
                    description=description,
                    need_answer=need if arm == "treatment" else None,
                    affected_answer=affected if arm == "treatment" else None,
                    blocked_answer=randomizer.choice(("yes", "partially", "no")) if arm == "treatment" else None,
                    experiment_arm=arm,
                    status="closed",
                    resolving_team=fixed_team,
                    first_resolver_team=assigned_team,
                    closing_team=fixed_team,
                    fixed_by_team=fixed_team,
                    resolution_code="synthetic_resolved",
                    access_request_confirmed=has_access_request if arm == "treatment" else None,
                    approval_requested_at=approval_requested_at,
                    approval_decided_at=approval_decided_at,
                    created_at=created_at,
                    updated_at=closed_at,
                    started_at=started_at,
                    first_touch_at=first_assigned_at,
                    closed_at=closed_at,
                    channel="portal",
                    scenario="baseline",
                    synthetic=True,
                )
                if randomizer.random() < 0.234 and employee.id in previous_ticket:
                    ticket.parent_ticket_id = previous_ticket[employee.id].id
                db.add(ticket)
                db.flush()
                first_assignment = AssignmentHistory(
                    ticket_id=ticket.id,
                    team=assigned_team,
                    kind="legacy",
                    source_user_id=resolver_by_team[assigned_team].id,
                    assigned_at=first_assigned_at,
                    ended_at=handoff_at if misroute_flags[item_index] else closed_at,
                )
                db.add(first_assignment)
                if misroute_flags[item_index]:
                    db.add(
                        AssignmentHistory(
                            ticket_id=ticket.id,
                            team=fixed_team,
                            kind="resolver_handoff",
                            source_user_id=resolver_by_team[assigned_team].id,
                            assigned_at=handoff_at,
                            ended_at=closed_at,
                        )
                    )
                if has_access_request:
                    approval = ApprovalRequest(
                        ticket_id=ticket.id,
                        action_type="access_grant",
                        status="approved",
                        requested_at=approval_requested_at,
                        decided_at=approval_decided_at,
                        decided_by_user_id=approver.id,
                        decision_note="Synthetic historical approval.",
                    )
                    db.add(approval)
                db.add(
                    IntakeEvent(
                        employee_id=employee.employee_id or "",
                        arm=arm,
                        started_at=created_at - timedelta(minutes=intake_minutes),
                        submitted_at=created_at,
                        ticket_id=ticket.id,
                    )
                )
                previous_ticket[employee.id] = ticket
                arm_tickets.append(ticket)
                all_tickets.append(ticket)
                if ticket_number % 250 == 0:
                    db.flush()

        _apply_csat_and_reopens(arm_tickets, randomizer)
    db.commit()
    return all_tickets


def _apply_csat_and_reopens(tickets: list[Ticket], randomizer: random.Random) -> None:
    """Assign exactly 40% balanced 3.6-average CSAT and an 8% reopen rate."""

    csat_count = round(len(tickets) * 0.40)
    score_counts = {
        1: round(csat_count * 0.05),
        2: round(csat_count * 0.10),
        3: round(csat_count * 0.25),
        4: round(csat_count * 0.40),
    }
    score_counts[5] = csat_count - sum(score_counts.values())
    scores = [score for score, count in score_counts.items() for _ in range(count)]
    randomizer.shuffle(scores)
    csat_tickets = randomizer.sample(tickets, csat_count)
    now = datetime.now(timezone.utc)
    for ticket, score in zip(csat_tickets, scores, strict=True):
        ticket.csat_score = score
        ticket.csat_at = ticket.closed_at
    reopen_count = round(len(tickets) * 0.08)
    for ticket in randomizer.sample(tickets, reopen_count):
        duration = (ticket.closed_at - ticket.created_at).total_seconds()
        ticket.reopened_at = ticket.created_at + timedelta(seconds=duration * 0.8)


def populate_database(db: Session, demo_password: str, ticket_count: int = DEFAULT_TICKET_COUNT) -> dict[str, int]:
    """Populate an empty database with the deterministic deck-matched baseline."""

    if db.query(User).first():
        raise RuntimeError("Database already contains users; refusing to overwrite seeded or live data")
    return _populate_database(db, demo_password, ticket_count)


def seed_if_empty(db: Session, demo_password: str, ticket_count: int = DEFAULT_TICKET_COUNT) -> bool:
    """Seed a baseline only when no users exist; return whether seeding occurred."""

    if db.query(User).first():
        return False
    _populate_database(db, demo_password, ticket_count)
    return True


def _populate_database(db: Session, demo_password: str, ticket_count: int) -> dict[str, int]:
    """Create demo identities and deterministic baseline tickets."""

    if ticket_count < 100:
        raise ValueError("Baseline seed requires at least 100 tickets")
    employees = create_demo_users(db, demo_password)
    randomizer = random.Random(20261204)
    tickets = _seed_tickets(db, employees, ticket_count, randomizer, datetime.now(timezone.utc))
    return {"tickets": len(tickets), "employees": sum(len(employees[arm]) for arm in ARM_NAMES)}


def baseline_summary(db: Session) -> list[dict[str, float | int | str]]:
    """Return counts, mean resolution, and history-based misroutes by arm/category."""

    from app.services.assignment import misroute_status

    tickets = db.query(Ticket).filter(Ticket.scenario == "baseline", Ticket.synthetic.is_(True)).all()
    rows: list[dict[str, float | int | str]] = []
    for arm in ARM_NAMES:
        for category in ("Other / unclear", "VPN access"):
            subset = [ticket for ticket in tickets if ticket.experiment_arm == arm and ticket.category == category]
            durations = [
                ((ticket.closed_at - ticket.created_at).total_seconds() / 3600)
                for ticket in subset
                if ticket.closed_at is not None
            ]
            misroutes = [ticket for ticket in subset if misroute_status(db, ticket) is True]
            rows.append(
                {
                    "arm": arm,
                    "category": category,
                    "tickets": len(subset),
                    "mean_hours": sum(durations) / len(durations) if durations else 0.0,
                    "misroutes": len(misroutes),
                    "misroute_rate": len(misroutes) / len(subset) if subset else 0.0,
                }
            )
    return rows


def print_baseline_summary(db: Session) -> None:
    """Print the seeded baseline summary table by arm and category."""

    for row in baseline_summary(db):
        print(
            f"{row['arm']:9} {row['category']:16} n={row['tickets']:4} "
            f"mean={row['mean_hours']:.2f}h misroutes={row['misroutes']:4} ({row['misroute_rate']:.1%})"
        )


def main() -> None:
    """Create schema, seed a fresh database, train, and print baseline/model metrics."""

    configured_password = get_settings().demo_password
    if configured_password is None:
        raise SystemExit("Set SUPPORT_DESK_DEMO_PASSWORD before seeding the demo database")
    Base.metadata.create_all(bind=engine)
    upgrade_sqlite_schema(engine)
    with SessionLocal() as db:
        populate_database(db, configured_password.get_secret_value())
        print_baseline_summary(db)
        from app.classifier import load_classifier, train_classifier

        trained_count = train_classifier(db)
        initialize_routing_settings(db)
        thresholds = get_confidence_thresholds(db)
        artifact = load_classifier()
    print(f"Seeded {DEFAULT_TICKET_COUNT} synthetic baseline tickets.")
    print(f"Routing thresholds: high={thresholds[0]:.2f} medium={thresholds[1]:.2f}")
    if trained_count and artifact is not None:
        metrics = artifact["metrics"]
        print(f"Hold-out n={metrics['holdout_size']} accuracy={metrics['overall_accuracy']:.1%}")
        print(f"Threshold sweep: {metrics['threshold_sweep']}")
        print(f"Confidence bands: {metrics['confidence_bands']}")