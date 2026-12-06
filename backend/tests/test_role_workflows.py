"""Integration tests for staff roles, permissions, and privileged approval safety."""

from datetime import datetime, timedelta, timezone

from app.models import ApprovalRequest, AssignmentHistory, AuditLog, Ticket, User
from app.security import hash_password
from app.services.assignment import misroute_status, wrong_queue_hours


def create_user(db_session, username: str, role: str, team: str | None = None) -> User:
    """Insert a user with test credentials and an optional resolver team."""

    user = User(
        username=username,
        employee_id=f"ROLE-{username}",
        display_name=f"Synthetic {username}",
        role=role,
        team=team,
        password_hash=hash_password("role-test-password"),
    )
    db_session.add(user)
    db_session.commit()
    return user


def login_headers(client, username: str) -> dict[str, str]:
    """Log in and return authorization headers for an existing test user."""

    response = client.post("/auth/login", json={"username": username, "password": "role-test-password"})
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def create_ticket(db_session, employee: User, status_value: str = "triage", team: str | None = None, band: str = "low") -> Ticket:
    """Create a synthetic ticket fixture for staff workflows."""

    now = datetime.now(timezone.utc)
    ticket = Ticket(
        employee_user_id=employee.id,
        category="Other / unclear",
        title="Synthetic test request",
        description="The sample application is not working.",
        experiment_arm="treatment",
        status=status_value,
        resolving_team=team,
        first_resolver_team=team,
        confidence=0.68,
        confidence_band=band,
        synthetic=True,
        created_at=now,
        updated_at=now,
    )
    db_session.add(ticket)
    db_session.commit()
    return ticket


def test_all_staff_roles_can_log_in_and_receive_their_role(client, db_session):
    """JWT login returns each of the requested staff roles unchanged."""

    role_usernames = {
        "triage_agent": "triage_login",
        "approver": "approver_login",
        "resolver": "resolver_login",
        "analyst": "analyst_login",
        "admin": "admin_login",
    }
    for role, username in role_usernames.items():
        create_user(db_session, username, role)
        response = client.post("/auth/login", json={"username": username, "password": "role-test-password"})
        assert response.status_code == 200
        assert response.json()["user"]["role"] == role
        profile = client.get("/auth/me", headers={"Authorization": f"Bearer {response.json()['access_token']}"})
        assert profile.status_code == 200
        assert profile.json()["role"] == role


def test_triage_agent_first_touch_and_human_route(client, db_session):
    """Triage queue is role-protected and human routing assigns a resolving team."""

    employee = create_user(db_session, "triage_employee", "employee")
    triage_user = create_user(db_session, "triage_worker", "triage_agent")
    ticket = create_ticket(db_session, employee)
    employee_headers = login_headers(client, "triage_employee")
    triage_headers = login_headers(client, "triage_worker")

    assert client.get("/staff/triage/queue", headers=employee_headers).status_code == 403
    queue = client.get("/staff/triage/queue", headers=triage_headers)
    assert queue.status_code == 200
    assert queue.json()[0]["id"] == ticket.id
    assert queue.json()[0]["first_touch_alert"] is False

    touched = client.post(f"/staff/triage/tickets/{ticket.id}/first-touch", headers=triage_headers)
    assert touched.status_code == 200
    assert touched.json()["first_touch_at"] is not None

    routed = client.post(
        f"/staff/triage/tickets/{ticket.id}/route",
        json={"team": "Identity and Access"},
        headers=triage_headers,
    )
    assert routed.status_code == 200
    assert routed.json()["assigned_team"] == "Identity and Access"
    assert routed.json()["first_resolver_team"] == "Identity and Access"
    assert routed.json()["status"] == "assigned"
    assert db_session.query(AuditLog).filter_by(event_type="triage_route").count() == 1


def test_resolver_closes_ticket_and_closing_team_is_ground_truth(client, db_session):
    """Only the assigned resolver team can work and close, setting closing_team."""

    employee = create_user(db_session, "resolver_employee", "employee")
    resolver = create_user(db_session, "identity_resolver", "resolver", "Identity and Access")
    other_resolver = create_user(db_session, "network_resolver", "resolver", "Network Access")
    ticket = create_ticket(db_session, employee, "assigned", "Identity and Access", "high")
    resolver_headers = login_headers(client, resolver.username)
    other_headers = login_headers(client, other_resolver.username)

    assert client.get("/staff/resolver/queue", headers=other_headers).json() == []
    assert client.post(f"/staff/resolver/tickets/{ticket.id}/start", headers=other_headers).status_code == 403
    started = client.post(f"/staff/resolver/tickets/{ticket.id}/start", headers=resolver_headers)
    assert started.status_code == 200
    assert started.json()["status"] == "in_progress"

    closed = client.post(
        f"/staff/resolver/tickets/{ticket.id}/close",
        json={"resolution_code": "fixed", "note": "Restored the synthetic test service."},
        headers=resolver_headers,
    )
    assert closed.status_code == 200
    assert closed.json()["status"] == "closed"
    assert closed.json()["closing_team"] == "Identity and Access"
    assert closed.json()["fixed_by_team"] == "Identity and Access"


def test_consult_counts_as_misroute_without_moving_ticket(client, db_session):
    """A wrong-team consult is measured even when it does not change ownership."""

    employee = create_user(db_session, "consult_employee", "employee")
    resolver = create_user(db_session, "consult_resolver", "resolver", "Network Access")
    ticket = create_ticket(db_session, employee, "assigned", "Network Access", "medium")
    db_session.add(
        AssignmentHistory(
            ticket_id=ticket.id,
            team="Network Access",
            kind="model_medium",
            assigned_at=ticket.created_at,
        )
    )
    db_session.commit()

    headers = login_headers(client, resolver.username)
    response = client.post(
        f"/staff/resolver/tickets/{ticket.id}/consult",
        json={"team": "Security Operations", "note": "Need security validation for this synthetic request."},
        headers=headers,
    )
    assert response.status_code == 200
    assert response.json()["assigned_team"] == "Network Access"
    assert response.json()["status"] == "assigned"
    ticket.fixed_by_team = "Network Access"
    db_session.commit()
    assert misroute_status(db_session, ticket) is True
    consult = db_session.query(AssignmentHistory).filter_by(ticket_id=ticket.id, kind="consult").one()
    assert consult.team == "Security Operations"
    assert db_session.query(AuditLog).filter_by(event_type="resolver_consult").count() == 1


def test_control_other_misroute_handoff_counts_wrong_queue_time(client, db_session):
    """A control Other ticket misrouted to the legacy team is measured after hand-off."""

    employee = create_user(db_session, "handoff_employee", "employee")
    employee.employee_id = "SYN-EMP-0001"
    db_session.commit()
    endpoint_resolver = create_user(db_session, "endpoint_resolver", "resolver", "Endpoint Support")
    security_resolver = create_user(db_session, "security_resolver", "resolver", "Security Operations")
    employee_headers = login_headers(client, employee.username)

    created = client.post(
        "/tickets",
        json={
            "category": "Other / unclear",
            "title": "Control ticket for legacy routing",
            "description": "The application returns an error during this synthetic control request.",
        },
        headers=employee_headers,
    )
    assert created.status_code == 201
    assert created.json()["experiment_arm"] == "control"
    assert created.json()["assigned_team"] == "Endpoint Support"
    ticket_id = created.json()["id"]
    initial_assignment = db_session.query(AssignmentHistory).filter_by(ticket_id=ticket_id).one()
    assert initial_assignment.kind == "legacy"
    initial_assignment.assigned_at = initial_assignment.assigned_at - timedelta(minutes=10)
    db_session.commit()

    endpoint_headers = login_headers(client, endpoint_resolver.username)
    handoff = client.post(
        f"/staff/resolver/tickets/{ticket_id}/handoff",
        json={"team": "Security Operations", "reason": "Endpoint team confirmed this belongs to security."},
        headers=endpoint_headers,
    )
    assert handoff.status_code == 200
    assert handoff.json()["assigned_team"] == "Security Operations"

    security_headers = login_headers(client, security_resolver.username)
    closed = client.post(
        f"/staff/resolver/tickets/{ticket_id}/close",
        json={"resolution_code": "fixed", "note": "Resolved by the security team."},
        headers=security_headers,
    )
    assert closed.status_code == 200
    ticket = db_session.get(Ticket, ticket_id)
    assert ticket is not None
    assert ticket.fixed_by_team == "Security Operations"
    assert misroute_status(db_session, ticket) is True
    assert wrong_queue_hours(db_session, ticket) > 0
    analyst = create_user(db_session, "handoff_analyst", "analyst")
    report = client.get("/analytics/summary?scenario=pilot", headers=login_headers(client, analyst.username))
    assert report.status_code == 200
    assert report.json()["by_arm"]["control"]["misroute_rate"] == 1.0


def test_privileged_ticket_requires_human_approval_and_never_grants_access(client, db_session):
    """Access grants create a pending request; resolver cannot decide it or close it pending."""

    employee = create_user(db_session, "access_employee", "employee")
    employee.employee_id = "DEMO-EMPLOYEE"
    db_session.commit()
    approver = create_user(db_session, "human_approver", "approver")
    approver.authority = "network_owner"
    resolver = create_user(db_session, "access_resolver", "resolver", "Network Access")
    employee_headers = login_headers(client, employee.username)

    response = client.post(
        "/tickets",
        json={
            "category": "VPN access",
            "title": "Please grant access to the VPN",
            "description": "Please grant access so I can connect to internal systems.",
            "need_answer": "VPN access",
            "affected_answer": "My account",
            "blocked_answer": "yes",
            "access_request_confirmed": "yes",
        },
        headers=employee_headers,
    )
    assert response.status_code == 201
    ticket_id = response.json()["id"]
    assert response.json()["approval_status"] == "pending"
    assert response.json()["status_message"] == "Your request is waiting for a human approval decision."
    approval = db_session.query(ApprovalRequest).filter_by(ticket_id=ticket_id).one()
    assert approval.action_type == "access_grant"
    assert approval.status == "pending"
    assert db_session.get(Ticket, ticket_id).approval_requested_at == db_session.get(Ticket, ticket_id).created_at

    if response.json()["status"] == "triage":
        create_user(db_session, "access_triage", "triage_agent")
        triage_headers = login_headers(client, "access_triage")
        routed = client.post(
            f"/staff/triage/tickets/{ticket_id}/route",
            json={"team": "Network Access"},
            headers=triage_headers,
        )
        assert routed.status_code == 200

    resolver_headers = login_headers(client, resolver.username)
    assert client.get("/approvals", headers=resolver_headers).status_code == 403
    assert client.post(
        f"/approvals/{approval.id}/decision",
        json={"decision": "approve", "note": "Not an approver."},
        headers=resolver_headers,
    ).status_code == 403
    assert client.post(
        f"/staff/resolver/tickets/{ticket_id}/close",
        json={"resolution_code": "fixed", "note": "Attempt while approval is pending."},
        headers=resolver_headers,
    ).status_code == 409

    approver_headers = login_headers(client, approver.username)
    queue = client.get("/approvals", headers=approver_headers)
    assert queue.status_code == 200
    assert queue.json()[0]["action_type"] == "access_grant"
    decision = client.post(
        f"/approvals/{approval.id}/decision",
        json={"decision": "approve", "note": "Approved by human for the synthetic test."},
        headers=approver_headers,
    )
    assert decision.status_code == 200
    assert decision.json()["status"] == "approved"

    db_session.refresh(approval)
    db_session.refresh(db_session.get(Ticket, ticket_id))
    persisted_ticket = db_session.get(Ticket, ticket_id)
    assert approval.decided_by_user_id == approver.id
    assert persisted_ticket is not None
    assert persisted_ticket.closed_at is None
    assert persisted_ticket.approval_decided_at == approval.decided_at
    assert persisted_ticket.status != "closed"
    assert db_session.query(AuditLog).filter_by(event_type="approval_decision").count() == 1
    paths = client.get("/openapi.json").json()["paths"]
    assert not any(
        forbidden in path.casefold()
        for path in paths
        for forbidden in ("bulk-approve", "grant", "provision")
    )


def test_control_approval_is_requested_only_after_resolver_accepts(client, db_session):
    """Control creates no approval at intake and lets its resolver request one after start."""

    employee = create_user(db_session, "control_access_employee", "employee")
    employee.employee_id = "SYN-EMP-0001"
    db_session.commit()
    resolver = create_user(db_session, "control_access_resolver", "resolver", "Network Access")
    employee_headers = login_headers(client, employee.username)

    created = client.post(
        "/tickets",
        json={
            "category": "VPN access",
            "title": "Please grant VPN access",
            "description": "Please grant access so I can connect.",
        },
        headers=employee_headers,
    )
    assert created.status_code == 201
    assert created.json()["experiment_arm"] == "control"
    assert created.json()["approval_status"] is None
    ticket_id = created.json()["id"]
    assert db_session.query(ApprovalRequest).filter_by(ticket_id=ticket_id).count() == 0

    resolver_headers = login_headers(client, resolver.username)
    early_request = client.post(f"/staff/resolver/tickets/{ticket_id}/request-approval", headers=resolver_headers)
    assert early_request.status_code == 409

    started = client.post(f"/staff/resolver/tickets/{ticket_id}/start", headers=resolver_headers)
    assert started.status_code == 200
    request = client.post(f"/staff/resolver/tickets/{ticket_id}/request-approval", headers=resolver_headers)
    assert request.status_code == 200
    assert request.json()["status"] == "pending"
    approval = db_session.query(ApprovalRequest).filter_by(ticket_id=ticket_id).one()
    assert approval.action_type == "access_grant"
    assert approval.requested_at is not None
    ticket = db_session.get(Ticket, ticket_id)
    assert ticket is not None
    assert ticket.approval_requested_at is not None


def test_unknown_control_action_still_requires_human_approval(client, db_session):
    """An unclassified control request is privileged even without access keywords."""

    employee = create_user(db_session, "unknown_control_employee", "employee")
    employee.employee_id = "SYN-EMP-0001"
    db_session.commit()
    resolver = create_user(db_session, "unknown_control_resolver", "resolver", "Endpoint Support")
    created = client.post(
        "/tickets",
        json={
            "category": "Other / unclear",
            "title": "I am not sure what to request",
            "description": "Please help me with this vague matter.",
        },
        headers=login_headers(client, employee.username),
    )
    assert created.status_code == 201
    ticket_id = created.json()["id"]
    assert created.json()["approval_status"] is None
    resolver_headers = login_headers(client, resolver.username)
    assert client.post(f"/staff/resolver/tickets/{ticket_id}/start", headers=resolver_headers).status_code == 200
    request = client.post(f"/staff/resolver/tickets/{ticket_id}/request-approval", headers=resolver_headers)
    assert request.status_code == 200
    assert request.json()["action_type"] == "unknown"
    assert db_session.query(ApprovalRequest).filter_by(ticket_id=ticket_id).count() == 1


def test_analyst_and_admin_views_are_protected_and_threshold_changes_audited(client, db_session):
    """Analysts can see synthetic comparisons; only admins can change routing gates."""

    analyst = create_user(db_session, "report_analyst", "analyst")
    admin = create_user(db_session, "settings_admin", "admin")
    employee = create_user(db_session, "metrics_employee", "employee")
    create_ticket(db_session, employee, "triage")
    analyst_headers = login_headers(client, analyst.username)
    admin_headers = login_headers(client, admin.username)

    report = client.get("/analytics/summary", headers=analyst_headers)
    assert report.status_code == 200
    assert report.json()["synthetic"] is True
    assert report.json()["total_tickets"] == 1
    treatment_metrics = report.json()["by_arm"]["treatment"]
    assert treatment_metrics["first_assignment_wait_mean_hours"] is None
    assert "approval_wait_mean_hours" in treatment_metrics
    assert "intake_abandonment_rate" in treatment_metrics
    decision = client.get("/analytics/decision", headers=analyst_headers)
    assert decision.status_code == 200
    assert decision.json()["verdict"] == "STOP"
    assert decision.json()["synthetic"] is True
    assert decision.json()["resolution_mean_difference_ci"]["resamples"] == 2000
    assert "experience_guardrail" in decision.json()["rules"]
    assert client.get("/admin/thresholds", headers=analyst_headers).status_code == 403

    defaults = client.get("/admin/thresholds", headers=admin_headers)
    assert defaults.status_code == 200
    assert defaults.json()["shadow_mode"] is True
    updated = client.put(
        "/admin/thresholds",
        json={
            "high_threshold": 0.92,
            "medium_threshold": 0.78,
            "shadow_mode": False,
            "override_reason": "Synthetic test exercises an explicit written go-live override.",
        },
        headers=admin_headers,
    )
    assert updated.status_code == 200
    assert updated.json() == {"high_threshold": 0.92, "medium_threshold": 0.78, "shadow_mode": False}
    invalid = client.put(
        "/admin/thresholds",
        json={"high_threshold": 0.76, "medium_threshold": 0.80},
        headers=admin_headers,
    )
    assert invalid.status_code == 422
    assert db_session.query(AuditLog).filter_by(event_type="routing_thresholds_changed").count() == 1


def test_stuck_flags_are_in_staff_queues_and_admin_can_configure_them(client, db_session):
    """Queue views flag stale work and admins can persist valid historical overrides."""

    employee = create_user(db_session, "stuck_queue_employee", "employee")
    triage_user = create_user(db_session, "stuck_queue_triage", "triage_agent")
    admin = create_user(db_session, "stuck_queue_admin", "admin")
    analyst = create_user(db_session, "stuck_queue_analyst", "analyst")
    resolver = create_user(db_session, "stuck_queue_resolver", "resolver", "Network Access")
    old_triage = create_ticket(db_session, employee, "triage")
    old_triage.created_at = datetime.now(timezone.utc) - timedelta(hours=12)
    old_triage.updated_at = old_triage.created_at
    old_assigned = create_ticket(db_session, employee, "assigned", "Network Access")
    old_assigned.created_at = datetime.now(timezone.utc) - timedelta(hours=13)
    old_assigned.updated_at = old_assigned.created_at
    settings_response = client.put(
        "/admin/stuck-thresholds",
        json={"p75_override_hours": 5, "p90_override_hours": 10},
        headers=login_headers(client, admin.username),
    )
    assert settings_response.status_code == 200
    assert settings_response.json()["p75_hours"] == 5
    assert settings_response.json()["p90_hours"] == 10

    queue = client.get("/staff/triage/queue", headers=login_headers(client, triage_user.username))
    assert queue.status_code == 200
    assert queue.json()[0]["stuck_level"] == "manager_escalation"
    assert queue.json()[0]["stuck_duration_hours"] >= 12
    assert db_session.query(AuditLog).filter_by(event_type="stuck_ticket_escalated", entity_id=str(old_triage.id)).count() == 1
    client.get("/staff/triage/queue", headers=login_headers(client, triage_user.username))
    assert db_session.query(AuditLog).filter_by(event_type="stuck_ticket_escalated", entity_id=str(old_triage.id)).count() == 1
    resolver_queue = client.get("/staff/resolver/queue", headers=login_headers(client, resolver.username))
    assert resolver_queue.status_code == 200
    assert resolver_queue.json()[0]["stuck_level"] == "manager_escalation"
    summary = client.get("/analytics/summary", headers=login_headers(client, analyst.username))
    assert summary.status_code == 200
    assert summary.json()["stuck_escalated"] == 2

    invalid = client.put(
        "/admin/stuck-thresholds",
        json={"p75_override_hours": 10, "p90_override_hours": 5},
        headers=login_headers(client, admin.username),
    )
    assert invalid.status_code == 422
    assert client.get("/admin/stuck-thresholds", headers=login_headers(client, triage_user.username)).status_code == 403
    assert db_session.query(AuditLog).filter_by(event_type="stuck_thresholds_changed").count() == 1


def test_shadow_report_is_labeled_and_checks_required_band_precision(client, db_session, monkeypatch):
    """The hold-out report is analyst/admin-only and reports precision gate results."""

    from app.routes import analytics_classifier as analytics_classifier_routes

    analyst = create_user(db_session, "shadow_analyst", "analyst")
    employee = create_user(db_session, "shadow_employee", "employee")
    monkeypatch.setattr(
        analytics_classifier_routes,
        "load_classifier",
        lambda: {
            "version": "test-model",
            "metrics": {
                "model_version": "test-model",
                "holdout_size": 30,
                "overall_accuracy": 0.70,
                "confidence_bands": {
                    "high": {"count": 0, "share": 0.0, "precision": 0.0, "coverage": 0.0},
                    "medium": {"count": 15, "share": 0.5, "precision": 0.80, "coverage": 0.5},
                    "low": {"count": 15, "share": 0.5, "precision": 0.60, "coverage": 0.5},
                },
                "reliability": [],
            },
        },
    )
    analyst_headers = login_headers(client, analyst.username)
    employee_headers = login_headers(client, employee.username)
    assert client.get("/analytics/shadow-report", headers=employee_headers).status_code == 403
    report = client.get("/analytics/shadow-report", headers=analyst_headers)
    assert report.status_code == 200
    body = report.json()
    assert body["label"] == "Shadow-mode estimate on synthetic data"
    assert body["bands"]["high"]["passes"] is False
    assert body["bands"]["medium"]["passes"] is True