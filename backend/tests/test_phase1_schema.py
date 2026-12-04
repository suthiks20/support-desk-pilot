"""Phase 1 schema checks for assignment, intake, and ticket outcome fields."""

from datetime import datetime, timezone

import pytest
from sqlalchemy.exc import IntegrityError

from app.models import AssignmentHistory, IntakeEvent, Ticket, User
from app.security import hash_password


def test_assignment_history_and_intake_event_persist(db_session):
    """The schema stores triage history, intake timing, and expanded ticket fields."""

    employee = User(
        username="phase1_employee",
        employee_id="PHASE1-EMP-1",
        display_name="Synthetic Phase One Employee",
        role="employee",
        password_hash=hash_password("test-password"),
    )
    db_session.add(employee)
    db_session.flush()
    now = datetime.now(timezone.utc)
    ticket = Ticket(
        employee_user_id=employee.id,
        category="Other / unclear",
        title="Synthetic unclear request",
        description="Synthetic schema test request.",
        experiment_arm="treatment",
        status="triage",
        access_request_confirmed=None,
        channel="portal",
        scenario="baseline",
        created_at=now,
        updated_at=now,
    )
    db_session.add(ticket)
    db_session.flush()
    assignment = AssignmentHistory(
        ticket_id=ticket.id,
        team=None,
        kind="triage_human",
        source_user_id=None,
        assigned_at=now,
    )
    intake = IntakeEvent(
        employee_id=employee.employee_id,
        arm="treatment",
        started_at=now,
        submitted_at=None,
        ticket_id=ticket.id,
    )
    db_session.add_all([assignment, intake])
    db_session.commit()

    persisted_ticket = db_session.get(Ticket, ticket.id)
    assert persisted_ticket is not None
    assert persisted_ticket.fixed_by_team is None
    assert persisted_ticket.started_at is None
    assert persisted_ticket.access_request_confirmed is None
    assert persisted_ticket.channel == "portal"
    assert persisted_ticket.parent_ticket_id is None
    assert persisted_ticket.assignment_history[0].team is None
    assert persisted_ticket.intake_events[0].submitted_at is None


def test_csat_score_is_limited_to_one_through_five(db_session):
    """The database constraint rejects CSAT values outside the 1-5 scale."""

    employee = User(
        username="phase1_csat_employee",
        employee_id="PHASE1-EMP-2",
        display_name="Synthetic CSAT Employee",
        role="employee",
        password_hash=hash_password("test-password"),
    )
    db_session.add(employee)
    db_session.flush()
    now = datetime.now(timezone.utc)
    ticket = Ticket(
        employee_user_id=employee.id,
        category="VPN access",
        title="Synthetic closed request",
        description="Synthetic CSAT constraint request.",
        experiment_arm="control",
        status="closed",
        csat_score=6,
        created_at=now,
        updated_at=now,
    )
    db_session.add(ticket)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()