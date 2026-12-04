"""Tests for deterministic synthetic seed generation."""

from app.models import Ticket, User
from app.seed import TEAMS, populate_database, stable_arm


def test_seed_creates_synthetic_tickets_and_all_roles(db_session):
    """Seed rows cover every team, role, and synthetic-data marker."""

    populate_database(db_session, "local-test-password", ticket_count=350)
    tickets = db_session.query(Ticket).all()
    users = db_session.query(User).all()
    assert len(tickets) == 350
    assert all(ticket.synthetic for ticket in tickets)
    assert {ticket.closing_team for ticket in tickets} == set(TEAMS)
    assert {user.role for user in users} >= {"employee", "triage_agent", "approver", "resolver", "analyst", "admin"}
    assert {ticket.experiment_arm for ticket in tickets} <= {"treatment", "control"}
    assert next(user for user in users if user.username == "demo_resolver").team == "Network Access"


def test_stable_arm_is_repeatable():
    """The same employee ID always maps to the same experiment arm."""

    assert stable_arm("SYN-EMP-0100") == stable_arm("SYN-EMP-0100")