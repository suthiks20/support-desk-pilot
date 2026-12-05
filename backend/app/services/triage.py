"""Weekly liaison triage capacity accounting."""

from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.models import RoutingDecision, RoutingSettings


def triage_capacity_state(db: Session, now: datetime | None = None) -> dict[str, int]:
    """Return ISO-week triage minutes used, capacity, and overflow count."""

    timestamp = now or datetime.now(timezone.utc)
    week_start = timestamp - timedelta(days=timestamp.weekday())
    week_start = week_start.replace(hour=0, minute=0, second=0, microsecond=0)
    settings = db.get(RoutingSettings, 1)
    capacity = settings.triage_weekly_capacity_minutes if settings else 1200
    decisions = (
        db.query(RoutingDecision)
        .filter(
            RoutingDecision.created_at >= week_start,
            RoutingDecision.decision_type.in_(("confidence_triage", "sensitive_triage", "triage_overflow")),
        )
        .all()
    )
    used = sum(2 for decision in decisions if decision.decision_type != "triage_overflow")
    overflow = sum(1 for decision in decisions if decision.decision_type == "triage_overflow")
    return {"used_minutes": used, "capacity_minutes": capacity, "overflow_count": overflow}
