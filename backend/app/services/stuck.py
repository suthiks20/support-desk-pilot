"""Historical P75/P90 stuck-ticket flags and one-time escalation auditing."""

import math
from datetime import datetime, timezone
from functools import lru_cache

from sqlalchemy.orm import Session

from app.models import AuditLog, RoutingSettings, Ticket
from app.schemas import StuckThresholdResponse


@lru_cache(maxsize=32)
def duration_percentiles(durations: tuple[float, ...]) -> tuple[float, float]:
    """Return nearest-rank P75/P90 open-duration thresholds from closed history."""

    if not durations:
        return 4.0, 8.0
    ordered = sorted(durations)

    def percentile(value: float) -> float:
        index = max(0, min(len(ordered) - 1, math.ceil(len(ordered) * value) - 1))
        return ordered[index]

    p75 = percentile(0.75)
    p90 = percentile(0.90)
    if p90 <= p75:
        p90 = p75 + 0.01
    return p75, p90


def _utc(value: datetime) -> datetime:
    """Normalize SQLite-naive datetimes to UTC-aware values."""

    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


def historical_thresholds(db: Session) -> tuple[float, float]:
    """Compute cached P75/P90 idle durations from closed baseline synthetic tickets."""

    rows = (
        db.query(Ticket.created_at, Ticket.closed_at, Ticket.last_activity_at)
        .filter(
            Ticket.synthetic.is_(True),
            Ticket.scenario == "baseline",
            Ticket.status == "closed",
            Ticket.closed_at.is_not(None),
        )
        .all()
    )
    durations = tuple(
        round(max(0.0, (_utc(last_activity or closed_at) - _utc(created_at)).total_seconds() / 3600), 4)
        for created_at, closed_at, last_activity in rows
        if closed_at is not None
    )
    return duration_percentiles(durations)


def get_stuck_thresholds(db: Session) -> StuckThresholdResponse:
    """Return effective historical thresholds and any persisted admin overrides."""

    historical_p75, historical_p90 = historical_thresholds(db)
    settings = db.get(RoutingSettings, 1)
    p75_override = settings.stuck_p75_override_hours if settings else None
    p90_override = settings.stuck_p90_override_hours if settings else None
    p75 = p75_override if p75_override is not None else historical_p75
    p90 = p90_override if p90_override is not None else historical_p90
    if p90 <= p75:
        p90 = p75 + 0.01
    return StuckThresholdResponse(
        p75_hours=p75,
        p90_hours=p90,
        p75_override_hours=p75_override,
        p90_override_hours=p90_override,
    )


def classify_stuck_duration(age_hours: float, p75_hours: float, p90_hours: float) -> str | None:
    """Return flag/escalate only when open age exceeds the historical percentile."""

    if age_hours > p90_hours:
        return "manager_escalation"
    if age_hours > p75_hours:
        return "lead_alert"
    return None


def classify_ticket(
    ticket: Ticket,
    p75_hours: float,
    p90_hours: float,
    now: datetime | None = None,
) -> dict[str, float | str | None]:
    """Return age and stuck severity for an open ticket."""

    current_time = now or datetime.now(timezone.utc)
    waiting_approval = any(
        request.status == "pending"
        for request in getattr(ticket, "approval_requests", [])
    )
    activity = ticket.last_activity_at or ticket.created_at
    idle_hours = 0.0 if waiting_approval else max(
        0.0,
        (current_time - _utc(activity)).total_seconds() / 3600,
    )
    level = None if ticket.closed_at is not None or ticket.status == "closed" else classify_stuck_duration(idle_hours, p75_hours, p90_hours)
    return {
        "stuck_level": level,
        "stuck_duration_hours": round(idle_hours, 2),
        "stuck_p75_hours": round(p75_hours, 2),
        "stuck_p90_hours": round(p90_hours, 2),
    }


def flag_queue_tickets(
    db: Session,
    tickets: list[Ticket],
    actor_user_id: int | None = None,
    now: datetime | None = None,
) -> dict[int, dict[str, float | str | None]]:
    """Classify tickets and audit each P90 escalation exactly once."""

    thresholds = get_stuck_thresholds(db)
    flags = {
        ticket.id: classify_ticket(ticket, thresholds.p75_hours, thresholds.p90_hours, now)
        for ticket in tickets
    }
    created = False
    for level, event_type in (
        ("lead_alert", "stuck_ticket_lead_alert"),
        ("manager_escalation", "stuck_ticket_escalated"),
    ):
        matching_ids = [str(ticket_id) for ticket_id, flag in flags.items() if flag["stuck_level"] == level]
        if not matching_ids:
            continue
        existing = {
            event.entity_id
            for event in db.query(AuditLog).filter(
                AuditLog.event_type == event_type,
                AuditLog.entity_type == "ticket",
                AuditLog.entity_id.in_(matching_ids),
            )
        }
        for ticket_id in matching_ids:
            if ticket_id in existing:
                continue
            db.add(
                AuditLog(
                    actor_user_id=actor_user_id,
                    event_type=event_type,
                    entity_type="ticket",
                    entity_id=ticket_id,
                    details_json=f'{{"severity":"{level}","source":"historical_idle"}}',
                )
            )
            created = True
    if created:
        db.commit()
    return flags