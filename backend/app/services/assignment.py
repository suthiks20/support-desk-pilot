"""Assignment history and routing outcome helpers."""

from datetime import datetime, timezone
from collections.abc import Sequence

from sqlalchemy.orm import Session

from app.models import AssignmentHistory, Ticket

TRIAGE_TEAM_NAMES = {"human triage", "triage"}


def _utc(value: datetime) -> datetime:
    """Normalize SQLite-naive datetimes to UTC-aware values."""

    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


def record_assignment(
    db: Session,
    ticket: Ticket,
    team: str | None,
    kind: str,
    source_user_id: int | None,
    assigned_at: datetime | None = None,
) -> AssignmentHistory:
    """End any open assignment segment and append the new assignment event."""

    timestamp = assigned_at or datetime.now(timezone.utc)
    for active in db.query(AssignmentHistory).filter(
        AssignmentHistory.ticket_id == ticket.id,
        AssignmentHistory.ended_at.is_(None),
    ):
        active.ended_at = timestamp
    assignment = AssignmentHistory(
        ticket_id=ticket.id,
        team=team,
        kind=kind,
        source_user_id=source_user_id,
        assigned_at=timestamp,
    )
    db.add(assignment)
    return assignment


def apply_resolver_handoff(
    db: Session,
    ticket: Ticket,
    destination_team: str,
    source_user_id: int,
    reason: str,
    assigned_at: datetime | None = None,
) -> AssignmentHistory:
    """Record an explicit resolver hand-off and move the ticket to the new team."""

    timestamp = assigned_at or datetime.now(timezone.utc)
    current_assignment = (
        db.query(AssignmentHistory)
        .filter(AssignmentHistory.ticket_id == ticket.id, AssignmentHistory.ended_at.is_(None))
        .order_by(AssignmentHistory.assigned_at.desc(), AssignmentHistory.id.desc())
        .first()
    )
    if current_assignment is not None:
        current_assignment.ended_at = timestamp
    assignment = AssignmentHistory(
        ticket_id=ticket.id,
        team=destination_team,
        kind="resolver_handoff",
        source_user_id=source_user_id,
        assigned_at=timestamp,
    )
    db.add(assignment)
    ticket.resolving_team = destination_team
    ticket.status = "assigned"
    ticket.updated_at = timestamp
    return assignment


def is_real_team(team: str | None) -> bool:
    """Return whether an assignment belongs to a resolver team, not triage."""

    return bool(team and team.strip().casefold() not in TRIAGE_TEAM_NAMES)


def ticket_assignments(
    db: Session,
    ticket: Ticket,
    assignments: Sequence[AssignmentHistory] | None = None,
) -> list[AssignmentHistory]:
    """Return a ticket's ordered assignment history, using a supplied cache when present."""

    if assignments is not None:
        return list(assignments)
    return (
        db.query(AssignmentHistory)
        .filter(AssignmentHistory.ticket_id == ticket.id)
        .order_by(AssignmentHistory.assigned_at.asc(), AssignmentHistory.id.asc())
        .all()
    )


def first_resolver_assignment(
    db: Session,
    ticket: Ticket,
    assignments: Sequence[AssignmentHistory] | None = None,
) -> AssignmentHistory | None:
    """Return the earliest assignment to a real resolver team."""

    return next(
        (
            assignment
            for assignment in ticket_assignments(db, ticket, assignments)
            if is_real_team(assignment.team)
        ),
        None,
    )


def misroute_status(
    db: Session,
    ticket: Ticket,
    assignments: Sequence[AssignmentHistory] | None = None,
) -> bool | None:
    """True when teams differ across real work or the fixed team differs from first team."""

    if not ticket.fixed_by_team:
        return None
    first_assignment = first_resolver_assignment(db, ticket, assignments)
    if first_assignment is None:
        return None
    real_teams = {
        assignment.team
        for assignment in ticket_assignments(db, ticket, assignments)
        if is_real_team(assignment.team)
    }
    return len(real_teams) > 1 or first_assignment.team != ticket.fixed_by_team


def ttfca_hours(
    db: Session,
    ticket: Ticket,
    assignments: Sequence[AssignmentHistory] | None = None,
) -> float | None:
    """Return hours until the first assignment to the eventual fixing team."""

    if not ticket.fixed_by_team:
        return None
    assignment = next(
        (
            item
            for item in ticket_assignments(db, ticket, assignments)
            if is_real_team(item.team) and item.team == ticket.fixed_by_team
        ),
        None,
    )
    if assignment is None:
        return None
    return max(0.0, (_utc(assignment.assigned_at) - _utc(ticket.created_at)).total_seconds() / 3600)


def wrong_queue_hours(
    db: Session,
    ticket: Ticket,
    assignments: Sequence[AssignmentHistory] | None = None,
) -> float | None:
    """Sum assignment time spent in real teams other than the team that fixed it."""

    if not ticket.fixed_by_team:
        return None
    total_seconds = 0.0
    for assignment in ticket_assignments(db, ticket, assignments):
        if not is_real_team(assignment.team) or assignment.team == ticket.fixed_by_team:
            continue
        end = assignment.ended_at or ticket.closed_at
        if end is not None:
            total_seconds += max(0.0, (_utc(end) - _utc(assignment.assigned_at)).total_seconds())
    return total_seconds / 3600