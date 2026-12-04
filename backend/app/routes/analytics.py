"""Synthetic-only analyst metrics API."""

import math
from datetime import datetime, timezone
from statistics import mean, median

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import require_roles
from app.models import RoutingDecision, Ticket, User
from app.classifier import load_classifier
from app.schemas import AnalystSummary, ArmMetrics
from app.services.assignment import misroute_status

router = APIRouter(prefix="/analytics", tags=["analyst reporting"])


@router.get("/shadow-report")
def shadow_report(
    _: User = Depends(require_roles("analyst", "admin")),
) -> dict:
    """Return hold-out precision and coverage by band, labeled as synthetic."""

    artifact = load_classifier()
    if artifact is None:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Synthetic model has not been trained")
    metrics = artifact["metrics"]
    bands = metrics["confidence_bands"]
    required_precision = {"high": 0.90, "medium": 0.75}
    report_bands = {}
    for band in ("high", "medium", "low"):
        band_metrics = bands[band]
        minimum = required_precision.get(band)
        precision = band_metrics["precision"] if band_metrics["count"] else None
        report_bands[band] = {
            "share": band_metrics["share"],
            "holdout_precision": precision,
            "minimum_precision": minimum,
            "passes": bool(precision is not None and minimum is not None and precision >= minimum)
            if minimum is not None
            else None,
        }
    return {
        "synthetic": True,
        "label": "Shadow-mode estimate on synthetic data",
        "model_version": metrics["model_version"],
        "holdout_size": metrics["holdout_size"],
        "overall_accuracy": metrics["overall_accuracy"],
        "bands": report_bands,
        "reliability": metrics["reliability"],
    }


def _hours(ticket: Ticket) -> float | None:
    """Return elapsed resolution hours, handling SQLite-naive timestamps."""

    if ticket.closed_at is None:
        return None
    start = ticket.created_at.replace(tzinfo=timezone.utc) if ticket.created_at.tzinfo is None else ticket.created_at
    end = ticket.closed_at.replace(tzinfo=timezone.utc) if ticket.closed_at.tzinfo is None else ticket.closed_at
    return max(0.0, (end - start).total_seconds() / 3600)


def _p90(values: list[float]) -> float | None:
    """Calculate nearest-rank P90 for a non-empty list."""

    if not values:
        return None
    ordered = sorted(values)
    return ordered[max(0, math.ceil(0.9 * len(ordered)) - 1)]


def _arm_metrics(db: Session, tickets: list[Ticket], decisions: dict[int, list[RoutingDecision]]) -> ArmMetrics:
    """Calculate the supported synthetic metrics for one experiment arm."""

    durations = [duration for ticket in tickets if (duration := _hours(ticket)) is not None]
    closed = [ticket for ticket in tickets if ticket.fixed_by_team is not None]
    misroutes = [ticket for ticket in closed if misroute_status(db, ticket) is True]
    auto_routed = [
        ticket
        for ticket in tickets
        if any(decision.decision_type in ("auto_route", "obvious_rule") for decision in decisions.get(ticket.id, []))
    ]
    overrides = [
        ticket
        for ticket in tickets
        if any(decision.overridden_by_user_id is not None for decision in decisions.get(ticket.id, []))
    ]
    return ArmMetrics(
        tickets=len(tickets),
        mean_resolution_hours=round(mean(durations), 2) if durations else None,
        median_resolution_hours=round(median(durations), 2) if durations else None,
        p90_resolution_hours=round(_p90(durations), 2) if durations else None,
        misroute_rate=round(len(misroutes) / len(closed), 4) if closed else None,
        auto_routed_share=round(len(auto_routed) / len(tickets), 4) if tickets else 0,
        override_rate=round(len(overrides) / len(tickets), 4) if tickets else 0,
    )


@router.get("/summary", response_model=AnalystSummary)
def summary(
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("analyst", "admin")),
) -> AnalystSummary:
    """Compare current synthetic treatment and control outcomes without PII."""

    tickets = db.query(Ticket).filter(Ticket.synthetic.is_(True)).all()
    ticket_ids = [ticket.id for ticket in tickets]
    all_decisions = db.query(RoutingDecision).filter(RoutingDecision.ticket_id.in_(ticket_ids)).all() if ticket_ids else []
    decision_map: dict[int, list[RoutingDecision]] = {}
    for decision in all_decisions:
        decision_map.setdefault(decision.ticket_id, []).append(decision)
    by_arm = {
        arm: _arm_metrics(db, [ticket for ticket in tickets if ticket.experiment_arm == arm], decision_map)
        for arm in ("treatment", "control")
    }
    open_triage = [ticket for ticket in tickets if ticket.status == "triage"]
    now = datetime.now(timezone.utc)
    triage_ages = [
        max(0, int((now - (ticket.created_at.replace(tzinfo=timezone.utc) if ticket.created_at.tzinfo is None else ticket.created_at)).total_seconds() // 60))
        for ticket in open_triage
    ]
    return AnalystSummary(
        total_tickets=len(tickets),
        open_triage=len(open_triage),
        triage_age_minutes=max(triage_ages, default=0),
        by_arm=by_arm,
    )