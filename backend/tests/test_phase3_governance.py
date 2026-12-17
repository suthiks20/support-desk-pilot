"""Focused tests for v10 routing gates and governance controls."""

import json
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
    assert choose_high_threshold(threshold_sweep([0.75, 0.8], [True, True])) == 0.80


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
    routing_decision = db_session.query(RoutingDecision).filter_by(ticket_id=ticket.id).one()
    assert "SyntheticOS" in routing_decision.inputs_json
    assert "Tunnel unavailable" in routing_decision.inputs_json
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


def test_admin_can_edit_timeout_and_capacity_and_authority_is_strict(client, db_session):
    """Admin workflow settings are audited and non-matching approvers cannot decide."""

    admin = create_admin(db_session)
    headers = login_headers(client, admin.username)
    response = client.put(
        "/admin/routing-workflow-settings",
        json={"clarification_timeout_minutes": 1, "triage_weekly_capacity_minutes": 6},
        headers=headers,
    )
    assert response.status_code == 200
    assert response.json() == {"clarification_timeout_minutes": 1, "triage_weekly_capacity_minutes": 6}
    assert db_session.query(AuditLog).filter_by(event_type="routing_workflow_settings_changed").count() == 1

    employee = User(
        username="authority_employee",
        employee_id="AUTHORITY-EMP",
        display_name="Authority Employee",
        role="employee",
        password_hash=hash_password("authority-password"),
    )
    wrong_approver = User(
        username="wrong_authority",
        employee_id="WRONG-AUTHORITY",
        display_name="Wrong Authority",
        role="approver",
        authority="security_owner",
        password_hash=hash_password("authority-password"),
    )
    db_session.add_all([employee, wrong_approver])
    db_session.flush()
    ticket = Ticket(
        employee_user_id=employee.id,
        category="VPN access",
        title="VPN access",
        description="Need VPN access",
        experiment_arm="treatment",
        status="assigned",
        synthetic=True,
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
    )
    db_session.add(ticket)
    db_session.flush()
    approval = ApprovalRequest(
        ticket_id=ticket.id,
        action_type="access_grant",
        status="pending",
        requested_at=datetime.now(timezone.utc),
        context_summary="Needed: VPN access | Affected: account",
        authority="network_owner",
    )
    db_session.add(approval)
    db_session.commit()
    wrong_headers = login_headers(client, wrong_approver.username, "authority-password")
    denied = client.post(
        f"/approvals/{approval.id}/decision",
        json={"decision": "approve", "note": "Attempt by wrong authority."},
        headers=wrong_headers,
    )
    assert denied.status_code == 403


def test_week6_gate_computes_closed_ticket_shadow_predictions(client, db_session, monkeypatch):
    """The live-mode gate measures real model predictions over closed synthetic tickets."""

    analyst = User(
        username="gate_analyst",
        employee_id="GATE-ANALYST",
        display_name="Gate Analyst",
        role="analyst",
        password_hash=hash_password("gate-password"),
    )
    employee = User(
        username="gate_employee",
        employee_id="GATE-EMP",
        display_name="Gate Employee",
        role="employee",
        password_hash=hash_password("gate-password"),
    )
    db_session.add_all([analyst, employee])
    db_session.flush()
    now = datetime.now(timezone.utc)
    for index in range(10):
        db_session.add(Ticket(
            employee_user_id=employee.id,
            category="Other / unclear",
            title=f"Closed ticket {index}",
            description="Synthetic closed ticket",
            experiment_arm="treatment",
            status="closed",
            fixed_by_team="Network Access",
            closing_team="Network Access",
            synthetic=True,
            created_at=now - timedelta(hours=4),
            updated_at=now,
            closed_at=now,
        ))
    db_session.commit()
    monkeypatch.setattr("app.services.gate.load_classifier", lambda: _fake_artifact(0.95))
    headers = login_headers(client, analyst.username, "gate-password")
    passed = client.get("/analytics/week6-gate", headers=headers)
    assert passed.status_code == 200
    assert passed.json()["passed"] is True
    assert passed.json()["evaluated_tickets"] == 10
    monkeypatch.setattr("app.services.gate.load_classifier", lambda: _fake_artifact(0.5))
    failed = client.get("/analytics/week6-gate", headers=headers)
    assert failed.json()["passed"] is False
    assert failed.json()["coverage"] == 0


def test_grant_lookalike_no_routes_to_triage_and_unknown_creates_approval(client, db_session):
    """A denied grant-lookalike is triaged; unknown action remains approval-controlled."""

    employee = User(
        username="grant_lookalike_employee",
        employee_id="DEMO-EMPLOYEE",
        display_name="Grant Lookalike Employee",
        role="employee",
        password_hash=hash_password("grant-password"),
    )
    db_session.add(employee)
    db_session.commit()
    headers = login_headers(client, employee.username, "grant-password")
    denied_grant = client.post(
        "/tickets",
        json={
            "category": "Other / unclear",
            "title": "VPN access issue",
            "description": "I need access to the VPN but this is not an access request.",
            "need_answer": "Help diagnose the VPN",
            "affected_answer": "My laptop",
            "blocked_answer": "no",
            "access_request_confirmed": "no",
        },
        headers=headers,
    )
    assert denied_grant.status_code == 201
    assert denied_grant.json()["confidence_band"] == "low"
    assert db_session.query(RoutingDecision).filter_by(
        ticket_id=denied_grant.json()["id"],
        decision_type="unmarked_grant_triage",
    ).count() == 1

    unknown = client.post(
        "/tickets",
        json={
            "category": "Other / unclear",
            "title": "Please review this request",
            "description": "Please review this request",
            "need_answer": "Please review this request",
            "affected_answer": "My account",
            "blocked_answer": "no",
            "access_request_confirmed": "no",
        },
        headers=headers,
    )
    assert unknown.status_code == 201
    assert unknown.json()["approval_status"] == "pending"


def test_triage_overflow_routes_to_suggested_team_after_exact_capacity(client, db_session, monkeypatch):
    """The first low-band intake after two triage minutes is overflow-assigned with top-three options."""

    from app.routing import RouteResult

    employee = User(
        username="overflow_employee",
        employee_id="DEMO-EMPLOYEE",
        display_name="Overflow Employee",
        role="employee",
        password_hash=hash_password("overflow-password"),
    )
    db_session.add(employee)
    db_session.flush()
    db_session.add(RoutingSettings(id=1, triage_weekly_capacity_minutes=2))
    prior = Ticket(
        employee_user_id=employee.id,
        category="Other / unclear",
        title="Prior low confidence",
        description="Prior ticket",
        experiment_arm="treatment",
        status="triage",
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
        synthetic=True,
    )
    db_session.add(prior)
    db_session.flush()
    db_session.add(RoutingDecision(
        ticket_id=prior.id,
        inputs_json="{}",
        suggested_team="Endpoint Support",
        confidence=0.4,
        confidence_band="low",
        decision_type="confidence_triage",
    ))
    db_session.commit()
    monkeypatch.setattr(
        "app.main.route_ticket",
        lambda *args, **kwargs: RouteResult(
            "Human Triage",
            "Endpoint Support",
            0.4,
            "low",
            "confidence_triage",
            "test-model",
            (("Endpoint Support", 0.4), ("Network Access", 0.3), ("Identity and Access", 0.2)),
        ),
    )
    headers = login_headers(client, employee.username, "overflow-password")
    response = client.post(
        "/tickets",
        json={
            "category": "Other / unclear",
            "title": "Another unclear ticket",
            "description": "A low confidence ticket for overflow.",
            "need_answer": "Help",
            "affected_answer": "Internal tools",
            "blocked_answer": "no",
            "access_request_confirmed": "no",
        },
        headers=headers,
    )
    assert response.status_code == 201
    ticket = db_session.get(Ticket, response.json()["id"])
    decision = db_session.query(RoutingDecision).filter_by(ticket_id=ticket.id).one()
    assert response.json()["status"] == "assigned"
    assert response.json()["assigned_team"] == "Endpoint Support"
    assert decision.decision_type == "triage_overflow"
    assert len(json.loads(decision.suggestions_json)) == 3


def test_live_ticket_is_pilot_and_never_in_baseline_summary(client, db_session):
    """POST /tickets writes pilot scenario and baseline analytics excludes it."""

    employee = User(
        username="scenario_employee",
        employee_id="DEMO-EMPLOYEE",
        display_name="Scenario Employee",
        role="employee",
        password_hash=hash_password("scenario-password"),
    )
    analyst = User(
        username="scenario_analyst",
        employee_id="SCENARIO-ANALYST",
        display_name="Scenario Analyst",
        role="analyst",
        password_hash=hash_password("scenario-password"),
    )
    db_session.add_all([employee, analyst])
    db_session.commit()
    employee_headers = login_headers(client, employee.username, "scenario-password")
    created = client.post(
        "/tickets",
        json={
            "category": "Other / unclear",
            "title": "Live scenario ticket",
            "description": "A ticket created through the live API.",
            "need_answer": "Diagnose issue",
            "affected_answer": "Synthetic tool",
            "blocked_answer": "no",
            "access_request_confirmed": "no",
        },
        headers=employee_headers,
    )
    assert created.status_code == 201
    ticket = db_session.get(Ticket, created.json()["id"])
    assert ticket.scenario == "pilot"
    analyst_headers = login_headers(client, analyst.username, "scenario-password")
    baseline = client.get("/analytics/summary?scenario=baseline", headers=analyst_headers)
    pilot = client.get("/analytics/summary?scenario=pilot", headers=analyst_headers)
    assert baseline.status_code == pilot.status_code == 200
    assert baseline.json()["total_tickets"] == 0
    assert pilot.json()["total_tickets"] == 1


def test_medium_band_ticket_enters_clarifying_status(client, db_session, monkeypatch):
    """A medium-confidence treatment ticket created through the API enters clarifying."""

    from app.routing import RouteResult

    employee = User(
        username="medium_scenario_employee",
        employee_id="DEMO-EMPLOYEE",
        display_name="Medium Scenario Employee",
        role="employee",
        password_hash=hash_password("medium-password"),
    )
    db_session.add(employee)
    db_session.commit()
    monkeypatch.setattr(
        "app.main.route_ticket",
        lambda *args, **kwargs: RouteResult(
            "Endpoint Support",
            "Endpoint Support",
            0.72,
            "medium",
            "flagged_route",
            "test-model",
            (("Endpoint Support", 0.72),),
        ),
    )
    headers = login_headers(client, employee.username, "medium-password")
    created = client.post(
        "/tickets",
        json={
            "category": "Other / unclear",
            "title": "Medium synthetic ticket",
            "description": "Needs a single clarifying question.",
            "need_answer": "Diagnose issue",
            "affected_answer": "A synthetic tool",
            "blocked_answer": "no",
            "access_request_confirmed": "no",
        },
        headers=headers,
    )
    assert created.status_code == 201
    assert created.json()["status"] == "clarifying"


def _fake_artifact(confidence: float) -> dict:
    """Stand in for the trained model with a fixed Network Access probability."""

    import numpy as np

    class FakeModel:
        classes_ = np.array(["Network Access", "Other"])

        def predict_proba(self, texts):
            return np.array([[confidence, 1 - confidence] for _ in texts])

    return {"model": FakeModel()}