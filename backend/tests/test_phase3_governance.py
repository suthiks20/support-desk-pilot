"""Focused tests for v10 routing gates and governance controls."""

from datetime import datetime, timezone

from app.classifier import load_classifier
from app.ml.train import choose_high_threshold, threshold_sweep
from app.models import AuditLog, RoutingSettings, User
from app.security import hash_password
from app.services.gate import evaluate_week6_gate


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
