"""Tests for JWT login and role enforcement."""

from app.models import User
from app.security import hash_password


def create_user(db_session, role: str = "employee") -> User:
    """Insert a user with a known test password."""

    user = User(
        username=f"test_{role}",
        employee_id=f"TEST-{role}",
        display_name=f"Test {role}",
        role=role,
        password_hash=hash_password("correct-horse-battery"),
    )
    db_session.add(user)
    db_session.commit()
    return user


def test_login_returns_token_and_me_requires_it(client, db_session):
    """A valid login yields a bearer token usable on the identity endpoint."""

    create_user(db_session)
    response = client.post(
        "/auth/login",
        json={"username": "test_employee", "password": "correct-horse-battery"},
    )
    assert response.status_code == 200
    token = response.json()["access_token"]
    assert client.get("/auth/me").status_code == 401
    profile = client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert profile.status_code == 200
    assert profile.json()["role"] == "employee"


def test_login_rejects_bad_password_and_admin_route_checks_role(client, db_session):
    """Invalid credentials fail and employee tokens cannot access admin routes."""

    create_user(db_session)
    bad_login = client.post(
        "/auth/login",
        json={"username": "test_employee", "password": "incorrect"},
    )
    assert bad_login.status_code == 401
    login = client.post(
        "/auth/login",
        json={"username": "test_employee", "password": "correct-horse-battery"},
    )
    response = client.get(
        "/admin/ping",
        headers={"Authorization": f"Bearer {login.json()['access_token']}"},
    )
    assert response.status_code == 403