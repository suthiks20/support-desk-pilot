"""Synthetic-only analyst metrics API."""

import math
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from statistics import mean, median

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import require_roles
from app.models import AssignmentHistory, AuditLog, IntakeEvent, RoutingDecision, Ticket, User
from app.classifier import load_classifier
from app.schemas import AnalystSummary, ArmMetrics, DecisionReport
from app.services.assignment import misroute_status, ttfca_hours
from app.services.buckets import compute_time_buckets
from app.services.stats import bootstrap_treatment_control_difference, evaluate_pilot_decision
from app.services.stuck import flag_queue_tickets

router = APIRouter(prefix="/analytics", tags=["analyst reporting"])


@router.get("/week6-gate")
def week6_gate(
    _: User = Depends(require_roles("analyst", "admin")),
) -> dict[str, object]:
    """Return the deployment gate for shadow predictions on closed tickets."""

    artifact = load_classifier()
    if artifact is None:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Synthetic model has not been trained")
    metrics = artifact["metrics"]
    high = metrics["confidence_bands"]["high"]
    coverage = float(high["share"])
    precision = high["precision"] if high["count"] else None
    passed = coverage >= 0.30 and precision is not None and float(precision) >= 0.90
    return {
        "synthetic": True,
        "passed": passed,
        "minimum_coverage": 0.30,
        "minimum_precision": 0.90,
        "coverage": coverage,
        "precision": precision,
        "shadow_mode_default": True,
    }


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


def _p75(values: list[float]) -> float | None:
    """Calculate nearest-rank P75 for a non-empty list."""

    if not values:
        return None
    ordered = sorted(values)
    return ordered[max(0, math.ceil(0.75 * len(ordered)) - 1)]


def _mean(values: list[float]) -> float | None:
    """Return a rounded mean for non-empty values."""

    return round(mean(values), 2) if values else None


def _arm_metrics(
    db: Session,
    tickets: list[Ticket],
    decisions: dict[int, list[RoutingDecision]],
    assignment_history: dict[int, list[AssignmentHistory]],
) -> ArmMetrics:
    """Calculate resolution, assignment, bucket, approval, feedback, and intake metrics."""

    durations = [duration for ticket in tickets if (duration := _hours(ticket)) is not None]
    closed = [ticket for ticket in tickets if ticket.fixed_by_team is not None and ticket.closed_at is not None]
    misroutes = [
        ticket
        for ticket in closed
        if misroute_status(db, ticket, assignment_history.get(ticket.id, [])) is True
    ]
    ttfca_values = [
        value
        for ticket in closed
        if (value := ttfca_hours(db, ticket, assignment_history.get(ticket.id, []))) is not None
    ]
    buckets = [
        compute_time_buckets(db, ticket, assignments=assignment_history.get(ticket.id, [])).as_dict()
        for ticket in closed
    ]
    approvals = [
        max(0.0, _hours_between(ticket.approval_requested_at, ticket.approval_decided_at))
        for ticket in tickets
        if ticket.approval_requested_at and ticket.approval_decided_at
    ]
    csat_scores = [float(ticket.csat_score) for ticket in closed if ticket.csat_score is not None]
    triage = [ticket for ticket in tickets if ticket.status == "triage"]
    now = datetime.now(timezone.utc)
    triage_ages = [
        max(0.0, (now - (ticket.created_at.replace(tzinfo=timezone.utc) if ticket.created_at.tzinfo is None else ticket.created_at)).total_seconds() / 60)
        for ticket in triage
    ]
    intake_events = db.query(IntakeEvent).filter(IntakeEvent.arm == (tickets[0].experiment_arm if tickets else "")).all()
    intake_durations = [
        max(0.0, _hours_between(event.started_at, event.submitted_at) * 60)
        for event in intake_events
        if event.submitted_at is not None
    ]
    abandoned = [
        event
        for event in intake_events
        if event.submitted_at is None
        and (now - (event.started_at.replace(tzinfo=timezone.utc) if event.started_at.tzinfo is None else event.started_at)).total_seconds() >= 1800
    ]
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
        mean_resolution_hours=_mean(durations),
        median_resolution_hours=round(median(durations), 2) if durations else None,
        p75_resolution_hours=round(_p75(durations), 2) if durations else None,
        p90_resolution_hours=round(_p90(durations), 2) if durations else None,
        misroute_rate=round(len(misroutes) / len(closed), 4) if closed else None,
        ttfca_mean_hours=_mean(ttfca_values),
        ttfca_median_hours=round(median(ttfca_values), 2) if ttfca_values else None,
        first_assignment_wait_mean_hours=_mean([bucket["first_assignment_wait"] for bucket in buckets]),
        wrong_queue_time_mean_hours=_mean([bucket["wrong_queue_time"] for bucket in buckets]),
        approval_wait_mean_hours=_mean(approvals),
        idle_time_mean_hours=_mean([bucket["idle_time"] for bucket in buckets]),
        active_work_mean_hours=_mean([bucket["active_work"] for bucket in buckets]),
        auto_routed_share=round(len(auto_routed) / len(tickets), 4) if tickets else 0,
        override_rate=round(len(overrides) / len(tickets), 4) if tickets else 0,
        triage_queue_size=len(triage),
        triage_queue_age_minutes=round(max(triage_ages, default=0)),
        csat_mean=_mean(csat_scores),
        csat_response_rate=round(len(csat_scores) / len(closed), 4) if closed else 0,
        reopen_rate=round(sum(ticket.reopened_at is not None for ticket in closed) / len(closed), 4) if closed else 0,
        repeat_contact_rate=round(sum(ticket.parent_ticket_id is not None for ticket in tickets) / len(tickets), 4) if tickets else 0,
        intake_mean_minutes=_mean(intake_durations),
        intake_abandonment_rate=round(len(abandoned) / len(intake_events), 4) if intake_events else 0,
    )


def _hours_between(start: datetime | None, end: datetime | None) -> float:
    """Return elapsed hours while normalizing SQLite-naive timestamps."""

    if start is None or end is None:
        return 0.0
    start_utc = start.replace(tzinfo=timezone.utc) if start.tzinfo is None else start
    end_utc = end.replace(tzinfo=timezone.utc) if end.tzinfo is None else end
    return max(0.0, (end_utc - start_utc).total_seconds() / 3600)


def _build_summary(db: Session, scenario: str | None = None) -> AnalystSummary:
    """Build shared per-arm metrics, optionally restricted to one synthetic scenario."""

    query = db.query(Ticket).filter(Ticket.synthetic.is_(True))
    if scenario is not None:
        query = query.filter(Ticket.scenario == scenario)
    tickets = query.all()
    ticket_ids = [ticket.id for ticket in tickets]
    all_decisions = db.query(RoutingDecision).filter(RoutingDecision.ticket_id.in_(ticket_ids)).all() if ticket_ids else []
    decision_map: dict[int, list[RoutingDecision]] = {}
    for decision in all_decisions:
        decision_map.setdefault(decision.ticket_id, []).append(decision)
    assignment_history: dict[int, list[AssignmentHistory]] = defaultdict(list)
    if ticket_ids:
        for assignment in (
            db.query(AssignmentHistory)
            .filter(AssignmentHistory.ticket_id.in_(ticket_ids))
            .order_by(AssignmentHistory.assigned_at.asc(), AssignmentHistory.id.asc())
        ):
            assignment_history[assignment.ticket_id].append(assignment)
    by_arm = {
        arm: _arm_metrics(
            db,
            [ticket for ticket in tickets if ticket.experiment_arm == arm],
            decision_map,
            assignment_history,
        )
        for arm in ("treatment", "control")
    }
    open_triage = [ticket for ticket in tickets if ticket.status == "triage"]
    open_tickets = [ticket for ticket in tickets if ticket.status != "closed"]
    stuck_flags = flag_queue_tickets(db, open_tickets)
    now = datetime.now(timezone.utc)
    triage_ages = [
        max(0, int((now - (ticket.created_at.replace(tzinfo=timezone.utc) if ticket.created_at.tzinfo is None else ticket.created_at)).total_seconds() // 60))
        for ticket in open_triage
    ]
    return AnalystSummary(
        total_tickets=len(tickets),
        open_triage=len(open_triage),
        triage_age_minutes=max(triage_ages, default=0),
        stuck_flagged=sum(flag["stuck_level"] == "lead_alert" for flag in stuck_flags.values()),
        stuck_escalated=sum(flag["stuck_level"] == "manager_escalation" for flag in stuck_flags.values()),
        by_arm=by_arm,
    )


@router.get("/summary", response_model=AnalystSummary)
def summary(
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("analyst", "admin")),
) -> AnalystSummary:
    """Compare the requested synthetic outcome and time-bucket metrics by arm."""

    return _build_summary(db)


def _reopen_safety_stop(tickets: list[Ticket], now: datetime) -> bool:
    """Detect treatment reopen rates five points above control for two recent weeks."""

    for week_offset in (0, 1):
        end = now - timedelta(days=7 * week_offset)
        start = end - timedelta(days=7)
        week_tickets = [
            ticket
            for ticket in tickets
            if start <= (ticket.created_at.replace(tzinfo=timezone.utc) if ticket.created_at.tzinfo is None else ticket.created_at) < end
        ]
        rates: dict[str, float] = {}
        for arm in ("treatment", "control"):
            cohort = [ticket for ticket in week_tickets if ticket.experiment_arm == arm]
            if not cohort:
                rates[arm] = 0.0
            else:
                rates[arm] = sum(ticket.reopened_at is not None for ticket in cohort) / len(cohort)
        if rates["treatment"] - rates["control"] <= 0.05:
            return False
    return True


@router.get("/decision", response_model=DecisionReport)
def decision(
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("analyst", "admin")),
) -> DecisionReport:
    """Apply deck scale/iterate/stop rules using employee-cluster bootstrap intervals."""

    baseline_summary = _build_summary(db, scenario="baseline")
    summary_by_arm = {arm: metrics.model_dump() for arm, metrics in baseline_summary.by_arm.items()}
    tickets = db.query(Ticket).filter(Ticket.synthetic.is_(True), Ticket.scenario == "baseline").all()
    resolution_ci = bootstrap_treatment_control_difference(tickets, resamples=2000, seed=20261204)
    reopen_ci = bootstrap_treatment_control_difference(
        tickets,
        outcome=lambda ticket: float(ticket.reopened_at is not None),
        resamples=2000,
        seed=20261205,
    )
    privileged_error = db.query(AuditLog).filter(AuditLog.event_type == "privileged_action_error").first() is not None
    result = evaluate_pilot_decision(
        summary_by_arm["treatment"],
        summary_by_arm["control"],
        resolution_ci,
        reopen_ci,
        privileged_action_error=privileged_error,
        reopen_safety_stop=_reopen_safety_stop(tickets, datetime.now(timezone.utc)),
    )
    return DecisionReport.model_validate(result)