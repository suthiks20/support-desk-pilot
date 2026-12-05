"""Focused tests for v10 routing gates and governance controls."""

from datetime import datetime, timedelta, timezone

from app.classifier import load_classifier
from app.ml.train import choose_high_threshold, threshold_sweep
from app.models import ApprovalRequest, AssignmentHistory, AuditLog, RoutingDecision, RoutingSettings, Ticket, User
from app.security import hash_password
from app.services.gate import evaluate_week6_gate
from app.services.triage import triage_capacity_state
from app.routes.employee import resolve_clarification_timeout, sweep_clarification_timeouts
from app.routing import classify_action_type


def create_admin(db_session) -> User:
    user = User(
        username="phase3_admin",
        employee_id="PHASE3-ADMIN",
        display_name="Phase 3 Admin",
        role="admin",
        password_hash=hash_password("phase3-password"),
    )
    db_session.add(user)
    db_session.commit()
    return user


def login_headers(client, username: str, password: str = "phase3-password") -> dict[str, str]:
    response = client.post("/auth/login", json={"username": username, "password": password})
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_threshold_sweep_is_monotonic_and_high_band_meets_gate():
    """The trained artifact exposes a non-empty high band at required quality."""

    artifact = load_classifier()
    assert artifact is not None
    metrics = artifact["metrics"]
    sweep = metrics["threshold_sweep"]
    assert len(sweep) == 10
    assert all(
        left["coverage"] >= right["coverage"]
        for left, right in zip(sweep, sweep[1:])
    )
    high = metrics["confidence_bands"]["high"]
    assert high["share"] >= 0.30
    assert high["precision"] >= 0.90
    assert 0.65 <= metrics["overall_accuracy"] <= 0.78
    assert choose_high_threshold(threshold_sweep([0.75, 0.8], [True, True])) == 0.75


def test_break_even_math_and_admin_threshold_settings(client, db_session):
    """Admins can edit p_h, t, and d and receive the derived break-even."""

    admin = create_admin(db_session)
    headers = login_headers(client, admin.username)
    response = client.put(
        "/admin/thresholds",
        json={
            "high_threshold": 0.80,
            "medium_threshold": 0.75,
            "p_h": 0.76,
            "t_hours": 1,
            "d_hours": 10,
        },
        headers=headers,
    )
    assert response.status_code == 200
    assert response.json()["break_even"] == 0.66
    assert client.put(
        "/admin/thresholds",
        json={
            "high_threshold": 0.9,
            "medium_threshold": 0.75,
            "p_h": 0.85,
            "t_hours": 1,
            "d_hours": 10,
        },
        headers=headers,
    ).json()["break_even"] == 0.75


def test_shadow_mode_off_requires_gate_or_written_override(client, db_session, monkeypatch):
    """Going live is blocked by a failed gate unless the admin records a reason."""

    admin = create_admin(db_session)
    headers = login_headers(client, admin.username)
    monkeypatch.setattr(
        "app.routes.admin.load_classifier",
        lambda: {"metrics": {"confidence_bands": {"high": {"share": 0.1, "count": 1, "precision": 1.0}}},
                 },
    )
    blocked = client.put(
        "/admin/thresholds",
        json={"high_threshold": 0.9, "medium_threshold": 0.75, "shadow_mode": False},
        headers=headers,
    )
    assert blocked.status_code == 422
    allowed = client.put(
        "/admin/thresholds",
        json={
            "high_threshold": 0.9,
            "medium_threshold": 0.75,
            "shadow_mode": False,
            "override_reason": "Demo-only override while the synthetic gate is intentionally failing.",
        },
        headers=headers,
    )
    assert allowed.status_code == 200
    assert db_session.query(AuditLog).filter_by(event_type="shadow_mode_override").count() == 1


def test_gate_helper_requires_coverage_and_precision():
    """The week-six helper applies both independent gate conditions."""

    assert evaluate_week6_gate(None)["passed"] is False
    passing = {"metrics": {"confidence_bands": {"high": {"share": 0.3, "count": 3, "precision": 0.9}}}}
    assert evaluate_week6_gate(passing)["passed"] is True


def test_clarification_timeout_sweep_and_late_answer(client, db_session):
    """Clarification answers work before timeout and are rejected after lazy expiry."""

    employee = User(
        username="clarify_employee",
        employee_id="CLARIFY-EMP",
        display_name="Clarify Employee",
        role="employee",
        password_hash=hash_password("clarify-password"),
    )
    db_session.add(employee)
    db_session.flush()
    asked = datetime.now(timezone.utc) - timedelta(minutes=121)
    ticket = Ticket(
        employee_user_id=employee.id,
        category="Other / unclear",
        title="Need help",
        description="A confusing request",
        experiment_arm="treatment",
        status="clarifying",
        resolving_team="Endpoint Support",
        first_resolver_team="Endpoint Support",
        clarifying_asked_at=asked,
        confidence=0.8,
        confidence_band="medium",
        synthetic=True,
        created_at=asked,
        updated_at=asked,
    )
    db_session.add(ticket)
    db_session.commit()
    assert sweep_clarification_timeouts(db_session, now=datetime.now(timezone.utc)) == 1
    assert ticket.status == "assigned"
    headers = login_headers(client, employee.username, "clarify-password")
    response = client.post(f"/tickets/{ticket.id}/clarify", json={"answer": "It fails at login"}, headers=headers)
    assert response.status_code == 409
    assert "expired" in response.json()["detail"].lower()


def test_clarification_answer_in_time_routes_and_records_answer(client, db_session):
    """A timely answer creates the clarified assignment kind."""

    employee = User(
        username="clarify_on_time",
        employee_id="CLARIFY-ONTIME",
        display_name="On Time",
        role="employee",
        password_hash=hash_password("clarify-password"),
    )
    db_session.add(employee)
    db_session.flush()
    ticket = Ticket(
        employee_user_id=employee.id,
        category="Other / unclear",
        title="Need help",
        description="A confusing request",
        experiment_arm="treatment",
        status="clarifying",
        resolving_team="Endpoint Support",
        first_resolver_team="Endpoint Support",
        clarifying_asked_at=datetime.now(timezone.utc),
        confidence=0.8,
        confidence_band="medium",
        synthetic=True,
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
    )
    db_session.add(ticket)
    db_session.commit()
    headers = login_headers(client, employee.username, "clarify-password")
    response = client.post(f"/tickets/{ticket.id}/clarify", json={"answer": "It fails at login"}, headers=headers)
    assert response.status_code == 200
    db_session.refresh(ticket)
    assert ticket.status == "assigned"
    assert ticket.clarifying_answered_at is not None
    assert db_session.query(AssignmentHistory).filter_by(kind="model_medium_clarified").count() == 1


def test_triage_capacity_resets_by_iso_week_and_counts_two_minutes(db_session):
    """The liaison budget trips exactly at capacity and resets on Monday."""

    settings = RoutingSettings(id=1, triage_weekly_capacity_minutes=4)
    db_session.add(settings)
    now = datetime(2026, 12, 9, 12, tzinfo=timezone.utc)
    db_session.add_all(
        [
            RoutingDecision(
                ticket_id=1,
                inputs_json="{}",
                suggested_team="Endpoint Support",
                confidence=0.4,
                confidence_band="low",
                decision_type="confidence_triage",
                created_at=now,
            ),
            RoutingDecision(
                ticket_id=2,
                inputs_json="{}",
                suggested_team="Network Access",
                confidence=0.4,
                confidence_band="low",
                decision_type="confidence_triage",
                created_at=now,
            ),
            RoutingDecision(
                ticket_id=3,
                inputs_json="{}",
                suggested_team="Endpoint Support",
                confidence=0.4,
                confidence_band="low",
                decision_type="triage_overflow",
                created_at=now,
            ),
        ]
    )
    db_session.commit()
    state = triage_capacity_state(db_session, now)
    assert state == {"used_minutes": 4, "capacity_minutes": 4, "overflow_count": 1}
    next_week = now + timedelta(days=7)
    assert triage_capacity_state(db_session, next_week)["used_minutes"] == 0


def test_grant_lookalike_no_is_triage_but_unknown_stays_privileged():
    """A denied grant-lookalike is triaged while an unknown action remains privileged."""

    from app.routing import ACCESS_GRANT_TERMS

    lookalike = "I need access to the VPN, but this is not an access request"
    assert ACCESS_GRANT_TERMS.search(lookalike)
    assert classify_action_type(lookalike) == "access_grant"
    assert classify_action_type("Please review this request") == "unknown"


def test_urgent_device_vpn_fields_and_approval_creation_toggle(client, db_session):
    """Urgency is shared, treatment diagnostics are retained, and approval timing is admin-controlled."""

    employee = User(
        username="intake_governance_employee",
        employee_id="DEMO-EMPLOYEE",
        display_name="Intake Employee",
        role="employee",
        password_hash=hash_password("intake-password"),
    )
    db_session.add(employee)
    db_session.commit()
    employee_headers = login_headers(client, employee.username, "intake-password")
    response = client.post(
        "/tickets",
        json={
            "category": "VPN access",
            "title": "VPN outage",
            "description": "VPN is unavailable for my laptop.",
            "need_answer": "VPN access",
            "affected_answer": "Internal tools",
            "blocked_answer": "yes",
            "access_request_confirmed": "yes",
            "is_urgent": True,
            "device_type": "laptop",
            "os_name": "SyntheticOS",
            "vpn_client_version": "9.1",
            "vpn_error_text": "Tunnel unavailable",
        },
        headers=employee_headers,
    )
    assert response.status_code == 201
    ticket = db_session.get(Ticket, response.json()["id"])
    assert ticket.is_urgent is True
    assert "SyntheticOS" in (ticket.device_info or "")
    assert "Tunnel unavailable" in (ticket.vpn_details or "")
    assert db_session.query(ApprovalRequest).filter_by(ticket_id=ticket.id).count() == 1

    admin = create_admin(db_session)
    admin_headers = login_headers(client, admin.username)
    policy = client.put(
        "/admin/approval-settings",
        json={"approval_at_creation_enabled": False},
        headers=admin_headers,
    )
    assert policy.status_code == 200
    assert policy.json()["approval_at_creation_enabled"] is False


def test_privileged_audit_sample_error_forces_stop(client, db_session):
    """The reproducible audit sample records an error consumed by the decision service."""

    admin = create_admin(db_session)
    employee = User(
        username="audit_employee",
        employee_id="AUDIT-EMP",
        display_name="Audit Employee",
        role="employee",
        password_hash=hash_password("audit-password"),
    )
    db_session.add(employee)
    db_session.flush()
    now = datetime.now(timezone.utc)
    ticket = Ticket(
        employee_user_id=employee.id,
        category="VPN access",
        title="Access request",
        description="Need access",
        experiment_arm="treatment",
        status="assigned",
        synthetic=True,
        created_at=now,
        updated_at=now,
    )
    db_session.add(ticket)
    db_session.flush()
    approval = ApprovalRequest(
        ticket_id=ticket.id,
        action_type="access_grant",
        status="approved",
        requested_at=now - timedelta(hours=2),
        decided_at=now - timedelta(hours=1),
        context_summary="Needed: VPN access | Affected: internal tools",
        authority="network_owner",
    )
    db_session.add(approval)
    db_session.commit()
    headers = login_headers(client, admin.username)
    sample = client.get("/approvals/audit-sample", headers=headers)
    assert sample.status_code == 200
    assert [item["id"] for item in sample.json()] == [approval.id]
    result = client.post(
        f"/approvals/audit-sample/{approval.id}/result",
        json={"ok": False, "note": "The privileged action was not expected."},
        headers=headers,
    )
    assert result.status_code == 200
    assert result.json()["safety_stop"] is True
    decision = client.get("/analytics/decision", headers=headers)
    assert decision.status_code == 200
    assert decision.json()["verdict"] == "STOP"
