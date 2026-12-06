"""Exclusive five-bucket elapsed-time decomposition for synthetic support tickets."""

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from collections.abc import Sequence

from sqlalchemy.orm import Session

from app.models import AssignmentHistory, Ticket
from app.services.assignment import is_real_team


@dataclass(frozen=True)
class TimeBuckets:
    """Elapsed hours partitioned into the five case-study time buckets."""

    first_assignment_wait: float
    wrong_queue_time: float
    approval_wait: float
    idle_time: float
    active_work: float
    total_time: float

    def as_dict(self) -> dict[str, float]:
        """Return the bucket values as a JSON-friendly mapping."""

        return {key: round(value, 4) for key, value in asdict(self).items()}


def _utc(value: datetime) -> datetime:
    """Normalize SQLite-naive datetimes to UTC-aware values."""

    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


def _hours(start: datetime, end: datetime) -> float:
    """Return non-negative elapsed hours between two timestamps."""

    return max(0.0, (_utc(end) - _utc(start)).total_seconds() / 3600)


def _unoccupied_hours(start: datetime, end: datetime, occupied: list[tuple[datetime, datetime]]) -> float:
    """Return interval hours not already attributed to a higher-priority bucket."""

    interval_start = _utc(start)
    interval_end = _utc(end)
    if interval_end <= interval_start:
        return 0.0
    overlaps = sorted(
        (max(interval_start, _utc(left)), min(interval_end, _utc(right)))
        for left, right in occupied
        if min(interval_end, _utc(right)) > max(interval_start, _utc(left))
    )
    cursor = interval_start
    available_seconds = 0.0
    for overlap_start, overlap_end in overlaps:
        if overlap_start > cursor:
            available_seconds += (overlap_start - cursor).total_seconds()
        cursor = max(cursor, overlap_end)
    if cursor < interval_end:
        available_seconds += (interval_end - cursor).total_seconds()
    return available_seconds / 3600


def compute_time_buckets(
    db: Session,
    ticket: Ticket,
    as_of: datetime | None = None,
    assignments: Sequence[AssignmentHistory] | None = None,
) -> TimeBuckets:
    """Partition ticket age into first assignment, wrong queue, approval, idle, active."""

    end = ticket.closed_at or as_of or datetime.now(timezone.utc)
    total = _hours(ticket.created_at, end)
    assignments = list(assignments) if assignments is not None else (
        db.query(AssignmentHistory)
        .filter(AssignmentHistory.ticket_id == ticket.id)
        .order_by(AssignmentHistory.assigned_at.asc(), AssignmentHistory.id.asc())
        .all()
    )
    real_assignments = [assignment for assignment in assignments if is_real_team(assignment.team)]
    first_assignment = real_assignments[0] if real_assignments else None
    first_wait = _hours(ticket.created_at, first_assignment.assigned_at) if first_assignment else total
    if ticket.clarifying_asked_at:
        clarification_end = ticket.clarifying_answered_at or end
        first_wait = max(first_wait, min(total, _hours(ticket.clarifying_asked_at, clarification_end)))
    first_wait = min(total, first_wait)
    occupied: list[tuple[datetime, datetime]] = []
    if first_assignment:
        occupied.append((ticket.created_at, first_assignment.assigned_at))

    wrong_raw = 0.0
    if ticket.fixed_by_team:
        for assignment in real_assignments:
            if assignment.team == ticket.fixed_by_team:
                continue
            assignment_end = assignment.ended_at or end
            wrong_raw += _unoccupied_hours(assignment.assigned_at, assignment_end, occupied)
            occupied.append((assignment.assigned_at, assignment_end))
    wrong_queue = min(max(0.0, total - first_wait), wrong_raw)

    approval_raw = 0.0
    if ticket.approval_requested_at:
        approval_end = ticket.approval_decided_at or end
        approval_raw = _unoccupied_hours(ticket.approval_requested_at, approval_end, occupied)
        occupied.append((ticket.approval_requested_at, approval_end))
    approval_wait = min(max(0.0, total - first_wait - wrong_queue), approval_raw)

    fixing_assignment = next(
        (assignment for assignment in reversed(real_assignments) if assignment.team == ticket.fixed_by_team),
        None,
    )
    idle_start = fixing_assignment.assigned_at if fixing_assignment else None
    idle_end = ticket.started_at or end
    idle_raw = _unoccupied_hours(idle_start, idle_end, occupied) if idle_start else 0.0
    idle_time = min(max(0.0, total - first_wait - wrong_queue - approval_wait), idle_raw)
    if idle_start:
        occupied.append((idle_start, idle_end))
    active_work = max(0.0, total - first_wait - wrong_queue - approval_wait - idle_time)
    return TimeBuckets(first_wait, wrong_queue, approval_wait, idle_time, active_work, total)