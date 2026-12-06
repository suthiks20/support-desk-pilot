"""Tests for employee ticket creation, routing, and ownership."""

from app.models import ApprovalRequest, RoutingDecision, Ticket, User
from app.security import hash_password


def login_employee(db_session, client, username: str = "pilot_employee") -> str:
    """Create an employee, log in, and return a bearer token."""

    user = User(
        username=username,
        employee_id="PILOT-EMP-1001",
        display_name="Synthetic Pilot Employee",
        role="employee",
        password_hash=hash_password("test-password"),
    )
    db_session.add(user)
    db_session.commit()
    response = client.post("/auth/login", json={"username": username, "password": "test-password"})
    return response.json()["access_token"]


def test_treatment_ticket_requires_answers_and_vpn_routes(client, db_session):
    """Treatment requires intake answers and obvious VPN tickets route to Network Access."""

    token = login_employee(db_session, client)
    headers = {"Authorization": f"Bearer {token}"}
    assert client.get("/auth/me", headers=headers).json()["experiment_arm"] == "treatment"
    base_payload = {
        "category": "VPN access",
        "title": "VPN connection is failing",
        "description": "My company VPN disconnects whenever I join the office network.",
    }
    missing_answers = client.post("/tickets", json=base_payload, headers=headers)
    assert missing_answers.status_code == 422

    response = client.post(
        "/tickets",
        json={
            **base_payload,
            "need_answer": "Reconnect to the company VPN",
            "affected_answer": "I cannot reach internal tools",
            "blocked_answer": "yes",
                "access_request_confirmed": "no",
        },
        headers=headers,
    )
    assert response.status_code == 201
    assert response.json()["assigned_team"] == "Network Access"
    assert response.json()["status"] == "assigned"
    assert response.json()["experiment_arm"] == "treatment"
    assert response.json()["confidence"] is None
    assert response.json()["confidence_band"] == "rule"
    assert response.json()["approval_status"] is None
    assert db_session.query(RoutingDecision).count() == 1


def test_treatment_not_sure_opens_human_approval(client, db_session):
    """The treatment access question's not-sure answer is conservatively privileged."""

    token = login_employee(db_session, client)
    response = client.post(
        "/tickets",
        json={
            "category": "Other / unclear",
            "title": "Unclear synthetic request",
            "description": "I am not sure what kind of request this is.",
            "need_answer": "Help with a request",
            "affected_answer": "My account",
            "blocked_answer": "no",
            "access_request_confirmed": "not_sure",
        },
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 201
    assert response.json()["approval_status"] == "pending"
    ticket = db_session.query(Ticket).filter_by(id=response.json()["id"]).one()
    approval = db_session.query(ApprovalRequest).filter_by(ticket_id=ticket.id).one()
    assert ticket.access_request_confirmed is None
    assert ticket.approval_requested_at == ticket.created_at
    assert approval.action_type == "access_grant"


def test_control_ticket_skips_questions_and_uses_legacy_route(client, db_session):
    """Control uses the stable employee arm and category-based routing only."""

    token = login_employee(db_session, client, username="control_employee")
    employee = db_session.query(User).filter_by(username="control_employee").one()
    employee.employee_id = "PILOT-EMP-1005"
    db_session.commit()
    from app.experiment import stable_arm

    if stable_arm(employee.employee_id) != "control":
        employee.employee_id = "SYN-EMP-0004"
        db_session.commit()
    token_response = client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert token_response.json()["experiment_arm"] == "control"

    response = client.post(
        "/tickets",
        json={
            "category": "Other / unclear",
            "title": "Unclear application issue",
            "description": "I am not sure which team can help.",
            "is_urgent": True,
        },
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 201
    body = response.json()
    assert body["assigned_team"] == "Endpoint Support"
    assert body["confidence"] is None
    assert body["confidence_band"] is None
    ticket = db_session.query(Ticket).filter_by(id=body["id"]).one()
    assert ticket.need_answer is None
    assert ticket.affected_answer is None
    assert ticket.is_urgent is True


def test_ticket_status_is_private_to_owner(client, db_session):
    """Employees can list their tickets but cannot read another employee's ticket."""

    owner_token = login_employee(db_session, client)
    headers = {"Authorization": f"Bearer {owner_token}"}
    created = client.post(
        "/tickets",
        json={
            "category": "Other / unclear",
            "title": "Application is unavailable",
            "description": "I cannot open the tool I need for work.",
            "need_answer": "Restore application access",
            "affected_answer": "Only my account is affected",
            "blocked_answer": "yes",
            "access_request_confirmed": "no",
        },
        headers=headers,
    )
    ticket_id = created.json()["id"]
    assert client.get("/tickets", headers=headers).json()[0]["id"] == ticket_id

    other_user = User(
        username="other_employee",
        employee_id="OTHER-EMP-1",
        display_name="Other Employee",
        role="employee",
        password_hash=hash_password("test-password"),
    )
    db_session.add(other_user)
    db_session.commit()
    other_login = client.post("/auth/login", json={"username": "other_employee", "password": "test-password"})
    private_response = client.get(
        f"/tickets/{ticket_id}",
        headers={"Authorization": f"Bearer {other_login.json()['access_token']}"},
    )
    assert private_response.status_code == 404