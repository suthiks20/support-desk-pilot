"""Tests for employee intake timing, follow-ups, CSAT, and reopen actions."""

from datetime import datetime, timedelta, timezone

from app.models import AssignmentHistory, IntakeEvent, Ticket, User
from app.security import hash_password


def create_user(db_session, username: str, role: str, employee_id: str | None = None) -> User:
    """Insert a test user with a stable optional pilot employee identifier."""

    user = User(
        username=username,
        employee_id=employee_id or f"EMP-{username}",
        display_name=f"Synthetic {username}",
        role=role,
        password_hash=hash_password("feedback-test-password"),
    )
    db_session.add(user)
    db_session.commit()
    return user


def login_headers(client, username: str) -> dict[str, str]:
    """Log in and return authorization headers."""

    response = client.post("/auth/login", json={"username": username, "password": "feedback-test-password"})
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def create_closed_ticket(db_session, employee: User, team: str = "Endpoint Support") -> Ticket:
    """Create an owned closed ticket for feedback-flow tests."""

    now = datetime.now(timezone.utc)
    ticket = Ticket(
        employee_user_id=employee.id,
        category="Other / unclear",
        title="Synthetic closed request",
        description="A closed ticket for testing employee feedback.",
        experiment_arm="control",
        status="closed",
        resolving_team=team,
        first_resolver_team=team,
        fixed_by_team=team,
        closing_team=team,
        resolution_code="fixed",
        created_at=now - timedelta(hours=4),
        updated_at=now,
        closed_at=now,
    )
    db_session.add(ticket)
    db_session.commit()
    return ticket


def test_intake_timing_followup_ownership_and_abandonment(client, db_session):
    """Submission links to its start event and the 30-minute abandonment rule is counted."""

    employee = create_user(db_session, "intake_employee", "employee", "SYN-EMP-0001")
    parent = create_closed_ticket(db_session, employee)
    employee_headers = login_headers(client, employee.username)

    started = client.post("/intake/start", headers=employee_headers)
    assert started.status_code == 201
    event = db_session.get(IntakeEvent, started.json()["event_id"])
    assert event is not None
    event.started_at = datetime.now(timezone.utc) - timedelta(minutes=10)
    db_session.commit()
    submitted = client.post(
        "/tickets",
        json={
            "category": "Other / unclear",
            "title": "Synthetic follow-up",
            "description": "A follow-up to the earlier synthetic request.",
            "intake_event_id": event.id,
            "parent_ticket_id": parent.id,
        },
        headers=employee_headers,
    )
    assert submitted.status_code == 201
    assert submitted.json()["parent_ticket_id"] == parent.id
    db_session.refresh(event)
    assert event.ticket_id == submitted.json()["id"]
    assert event.submitted_at is not None
    assert (event.submitted_at - event.started_at).total_seconds() >= 9 * 60

    other_employee = create_user(db_session, "intake_other_employee", "employee", "SYN-EMP-0002")
    other_response = client.post(
        "/tickets",
        json={
            "category": "Other / unclear",
            "title": "Invalid follow-up",
            "description": "This request must not link to another employee's ticket.",
            "need_answer": "Help with the earlier request",
            "affected_answer": "My test account",
            "blocked_answer": "no",
            "access_request_confirmed": "no",
            "parent_ticket_id": parent.id,
        },
        headers=login_headers(client, other_employee.username),
    )
    assert other_response.status_code == 404

    abandoned = client.post("/intake/start", headers=employee_headers)
    abandoned_event = db_session.get(IntakeEvent, abandoned.json()["event_id"])
    assert abandoned_event is not None
    abandoned_event.started_at = datetime.now(timezone.utc) - timedelta(minutes=31)
    db_session.commit()
    analyst = create_user(db_session, "intake_analyst", "analyst")
    summary = client.get("/analytics/summary", headers=login_headers(client, analyst.username))
    assert summary.status_code == 200
    assert summary.json()["by_arm"]["control"]["intake_abandonment_rate"] == 0.5


def test_employee_can_submit_csat_and_reopen_only_their_closed_tickets(client, db_session):
    """Feedback is owner-only and reopening starts a new resolver assignment."""

    employee = create_user(db_session, "feedback_employee", "employee")
    other_employee = create_user(db_session, "feedback_other_employee", "employee")
    ticket = create_closed_ticket(db_session, employee, "Identity and Access")
    employee_headers = login_headers(client, employee.username)

    assert client.post(f"/tickets/{ticket.id}/csat", json={"score": 6}, headers=employee_headers).status_code == 422
    assert client.post(f"/tickets/{ticket.id}/csat", json={"score": 4}, headers=employee_headers).status_code == 200
    assert ticket.csat_score == 4
    assert ticket.csat_at is not None
    assert client.post(f"/tickets/{ticket.id}/csat", json={"score": 5}, headers=employee_headers).status_code == 409
    assert client.post(
        f"/tickets/{ticket.id}/reopen",
        headers=login_headers(client, other_employee.username),
    ).status_code == 404

    reopened = client.post(f"/tickets/{ticket.id}/reopen", headers=employee_headers)
    assert reopened.status_code == 200
    assert reopened.json()["status"] == "assigned"
    assert reopened.json()["reopened_at"] is not None
    db_session.refresh(ticket)
    assert ticket.closed_at is None
    assert ticket.fixed_by_team is None
    assert ticket.resolving_team == "Identity and Access"
    assert db_session.query(AssignmentHistory).filter_by(ticket_id=ticket.id, kind="employee_reopen").count() == 1
