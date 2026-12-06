"""Tests for exclusive elapsed-time buckets and decision/statistics helpers."""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from app.models import AssignmentHistory, AuditLog, RoutingSettings, Ticket, User
from app.security import hash_password
from app.services.buckets import compute_time_buckets
from app.services.stats import bootstrap_treatment_control_difference, evaluate_pilot_decision
from app.services.stuck import classify_stuck_duration, duration_percentiles, flag_queue_tickets, get_stuck_thresholds


def test_time_buckets_remove_overlapping_approval_wait(db_session):
    """Overlapping treatment approval is assigned once and all five buckets sum to total."""

    employee = User(
        username="bucket_employee",
        employee_id="BUCKET-EMP-1",
        display_name="Synthetic Bucket Employee",
        role="employee",
        password_hash=hash_password("test-password"),
    )
    db_session.add(employee)
    db_session.flush()
    created = datetime.now(timezone.utc) - timedelta(hours=20)
    ticket = Ticket(
        employee_user_id=employee.id,
        category="Other / unclear",
        title="Synthetic bucket request",
        description="Synthetic bucket test.",
        experiment_arm="treatment",
        status="closed",
        fixed_by_team="Security Operations",
        resolving_team="Security Operations",
        created_at=created,
        updated_at=created + timedelta(hours=20),
        closed_at=created + timedelta(hours=20),
        started_at=created + timedelta(hours=7),
        approval_requested_at=created,
        approval_decided_at=created + timedelta(hours=5),
    )
    db_session.add(ticket)
    db_session.flush()
    db_session.add_all(
        [
            AssignmentHistory(
                ticket_id=ticket.id,
                team="Endpoint Support",
                kind="legacy",
                assigned_at=created + timedelta(hours=1),
                ended_at=created + timedelta(hours=4),
            ),
            AssignmentHistory(
                ticket_id=ticket.id,
                team="Security Operations",
                kind="resolver_handoff",
                assigned_at=created + timedelta(hours=4),
                ended_at=created + timedelta(hours=20),
            ),
        ]
    )
    db_session.commit()

    buckets = compute_time_buckets(db_session, ticket)
    assert buckets.first_assignment_wait == 1
    assert buckets.wrong_queue_time == 3
    assert buckets.approval_wait == 1
    assert buckets.idle_time == 2
    assert buckets.active_work == 13
    assert sum(
        (
            buckets.first_assignment_wait,
            buckets.wrong_queue_time,
            buckets.approval_wait,
            buckets.idle_time,
            buckets.active_work,
        )
    ) == buckets.total_time == 20


def test_clarification_delay_counts_toward_first_assignment_wait(db_session):
    """Time spent awaiting the employee's clarification is not counted as active work."""

    employee = User(
        username="clarification_bucket_employee",
        employee_id="CLARIFICATION-BUCKET",
        display_name="Clarification Bucket Employee",
        role="employee",
        password_hash=hash_password("test-password"),
    )
    db_session.add(employee)
    db_session.flush()
    created = datetime.now(timezone.utc) - timedelta(hours=5)
    ticket = Ticket(
        employee_user_id=employee.id,
        category="Other / unclear",
        title="Clarification wait",
        description="Waiting on one answer.",
        experiment_arm="treatment",
        status="assigned",
        resolving_team="Network Access",
        created_at=created,
        updated_at=created + timedelta(hours=5),
        clarifying_asked_at=created,
        clarifying_answered_at=created + timedelta(hours=2),
    )
    db_session.add(ticket)
    db_session.flush()
    db_session.add(AssignmentHistory(
        ticket_id=ticket.id,
        team="Network Access",
        kind="model_medium_clarified",
        assigned_at=created + timedelta(hours=2),
    ))
    db_session.commit()
    buckets = compute_time_buckets(db_session, ticket, as_of=created + timedelta(hours=5))
    assert buckets.first_assignment_wait == 2
    assert buckets.total_time == 5
    assert sum((
        buckets.first_assignment_wait,
        buckets.wrong_queue_time,
        buckets.approval_wait,
        buckets.idle_time,
        buckets.active_work,
    )) == 5


def test_cluster_bootstrap_is_reproducible_and_resamples_employee_groups():
    """The confidence interval uses stable employee clusters and fixed random seeds."""

    now = datetime.now(timezone.utc)
    tickets = [
        SimpleNamespace(
            experiment_arm=arm,
            employee_user_id=employee_id,
            created_at=now - timedelta(hours=hours),
            closed_at=now,
        )
        for arm, hours in (("treatment", 8.0), ("control", 10.0))
        for employee_id in range(10)
    ]
    first = bootstrap_treatment_control_difference(tickets, resamples=200, seed=19)
    second = bootstrap_treatment_control_difference(tickets, resamples=200, seed=19)
    assert first == second
    assert first["estimate"] == -2.0
    assert first["lower"] == -2.0
    assert first["upper"] == -2.0


def test_pilot_decision_rules_cover_scale_iterate_stop_and_safety():
    """Each deck verdict branch and the privileged-action safety stop is explicit."""

    control = {
        "median_resolution_hours": 23.0,
        "mean_resolution_hours": 23.26,
        "misroute_rate": 0.396,
        "csat_mean": 3.6,
        "reopen_rate": 0.08,
        "ttfca_mean_hours": 10.0,
        "repeat_contact_rate": 0.234,
    }
    treatment = {
        **control,
        "median_resolution_hours": 18.0,
        "mean_resolution_hours": 20.0,
        "misroute_rate": 0.18,
        "csat_mean": 3.9,
        "reopen_rate": 0.09,
        "ttfca_mean_hours": 4.0,
        "repeat_contact_rate": 0.18,
    }
    resolution_ci = {"estimate": -3.0, "lower": -5.0, "upper": -1.0, "resamples": 2000}
    reopen_ci = {"estimate": 0.01, "lower": -0.01, "upper": 0.02, "resamples": 2000}
    assert evaluate_pilot_decision(treatment, control, resolution_ci, reopen_ci)["verdict"] == "SCALE"
    scale_report = evaluate_pilot_decision(treatment, control, resolution_ci, reopen_ci)
    assert scale_report["rules"]["experience_target"] is True
    assert scale_report["rules"]["ttfca_diagnostic_50_percent"] is True
    assert scale_report["rules"]["repeat_contact_target"] is True

    one_primary = {**treatment, "misroute_rate": 0.25}
    assert evaluate_pilot_decision(one_primary, control, resolution_ci, reopen_ci)["verdict"] == "ITERATE"

    no_primaries = {**control, "median_resolution_hours": 23.0, "misroute_rate": 0.3}
    assert evaluate_pilot_decision(no_primaries, control, resolution_ci, reopen_ci)["verdict"] == "STOP"

    reopen_failure = {"estimate": 0.04, "lower": 0.02, "upper": 0.05, "resamples": 2000}
    assert evaluate_pilot_decision(treatment, control, resolution_ci, reopen_failure)["verdict"] == "STOP"
    assert evaluate_pilot_decision(treatment, control, resolution_ci, reopen_ci, privileged_action_error=True)["verdict"] == "STOP"
    experience_failure = {**treatment, "csat_mean": 3.5}
    experience_report = evaluate_pilot_decision(experience_failure, control, resolution_ci, reopen_ci)
    assert experience_report["verdict"] == "STOP"
    assert experience_report["rules"]["experience_guardrail"] is False


def test_stuck_percentiles_overrides_and_escalation_audit_are_deterministic(db_session):
    """Fixed history gives stable flags, admin overrides apply, and P90 audit is once-only."""

    assert duration_percentiles(tuple(float(value) for value in range(1, 101))) == (75.0, 90.0)
    assert classify_stuck_duration(75.0, 75.0, 90.0) is None
    assert classify_stuck_duration(75.1, 75.0, 90.0) == "lead_alert"
    assert classify_stuck_duration(90.1, 75.0, 90.0) == "manager_escalation"

    employee = User(
        username="stuck_employee",
        employee_id="STUCK-EMP-1",
        display_name="Synthetic Stuck Employee",
        role="employee",
        password_hash=hash_password("test-password"),
    )
    db_session.add(employee)
    db_session.flush()
    now = datetime.now(timezone.utc)
    ticket = Ticket(
        employee_user_id=employee.id,
        category="Other / unclear",
        title="Synthetic overdue request",
        description="This synthetic request is still open.",
        experiment_arm="control",
        status="assigned",
        created_at=now - timedelta(hours=12),
        updated_at=now - timedelta(hours=12),
    )
    settings = RoutingSettings(id=1, stuck_p75_override_hours=5, stuck_p90_override_hours=10)
    db_session.add_all([ticket, settings])
    db_session.commit()
    thresholds = get_stuck_thresholds(db_session)
    assert (thresholds.p75_hours, thresholds.p90_hours) == (5, 10)

    first = flag_queue_tickets(db_session, [ticket], actor_user_id=employee.id, now=now)
    second = flag_queue_tickets(db_session, [ticket], actor_user_id=employee.id, now=now)
    assert first[ticket.id]["stuck_level"] == "manager_escalation"
    assert second[ticket.id]["stuck_level"] == "manager_escalation"
    assert db_session.query(AuditLog).filter_by(event_type="stuck_ticket_escalated", entity_id=str(ticket.id)).count() == 1
