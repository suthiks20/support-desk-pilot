"""Tests for deployment startup policy and synthetic health reporting."""

import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace

from pydantic import SecretStr
from sqlalchemy import create_engine, inspect

from app import main
from app.database import upgrade_sqlite_schema
from app.models import Ticket, User


def test_sqlite_schema_upgrade_preserves_history_and_adds_reopen_kind():
    """Upgrade the earlier SQLite schema while preserving assignment history."""

    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "CREATE TABLE routing_settings (id INTEGER PRIMARY KEY, high_threshold FLOAT NOT NULL, "
            "medium_threshold FLOAT NOT NULL, updated_by_user_id INTEGER, updated_at DATETIME NOT NULL)"
        )
        connection.exec_driver_sql(
            "CREATE TABLE assignment_history ("
            "id INTEGER PRIMARY KEY, ticket_id INTEGER NOT NULL, team VARCHAR(80), "
            "kind VARCHAR(32) NOT NULL, source_user_id INTEGER, assigned_at DATETIME NOT NULL, "
            "ended_at DATETIME, CONSTRAINT ck_assignment_history_kind CHECK "
            "(kind IN ('rule', 'model_high', 'model_medium', 'triage_human', "
            "'employee_category', 'resolver_handoff', 'legacy')))"
        )
        connection.exec_driver_sql(
            "CREATE INDEX ix_assignment_history_ticket_id ON assignment_history(ticket_id)"
        )
        connection.exec_driver_sql(
            "INSERT INTO assignment_history (id, ticket_id, kind, assigned_at) "
            "VALUES (1, 25, 'legacy', '2025-01-01 00:00:00')"
        )

    upgrade_sqlite_schema(engine)
    with engine.connect() as connection:
        columns = {column["name"] for column in inspect(connection).get_columns("routing_settings")}
        assert {"stuck_p75_override_hours", "stuck_p90_override_hours"} <= columns
        assert connection.exec_driver_sql(
            "SELECT kind FROM assignment_history WHERE id = 1"
        ).scalar_one() == "legacy"
        connection.exec_driver_sql(
            "INSERT INTO assignment_history (id, ticket_id, kind, assigned_at) "
            "VALUES (2, 26, 'employee_reopen', '2025-01-02 00:00:00')"
        )
        assert connection.exec_driver_sql(
            "SELECT COUNT(*) FROM assignment_history"
        ).scalar_one() == 2
        indexes = {
            index["name"] for index in inspect(connection).get_indexes("assignment_history")
        }
        assert "ix_assignment_history_ticket_id" in indexes


def test_health_reports_synthetic_data_and_baseline_seed_state(client, db_session):
    """Health identifies synthetic mode and accurately reports baseline presence."""

    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "data": "synthetic", "seeded": False}

    employee = User(
        username="health_employee",
        employee_id="HEALTH-EMP-1",
        display_name="Synthetic Health Employee",
        role="employee",
        password_hash="test-hash",
    )
    db_session.add(employee)
    db_session.flush()
    now = datetime.now(timezone.utc)
    db_session.add(
        Ticket(
            employee_user_id=employee.id,
            category="Other / unclear",
            title="Synthetic baseline health ticket",
            description="A baseline row used only by the health test.",
            experiment_arm="control",
            status="closed",
            synthetic=True,
            scenario="baseline",
            created_at=now,
            updated_at=now,
        )
    )
    db_session.commit()
    assert client.get("/health").json()["seeded"] is True


def test_lifespan_seeds_when_requested_and_trains_missing_model(monkeypatch):
    """Startup calls seed-if-empty and uses generated synthetic examples as a fallback."""

    from app import classifier
    from app.seed import baseline

    calls: list[str] = []

    class EmptySession:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

    settings = SimpleNamespace(
        auto_seed=True,
        demo_password=SecretStr("synthetic-demo-password"),
        cors_origins="",
    )
    monkeypatch.setattr(main, "get_settings", lambda: settings)
    monkeypatch.setattr(main.Base.metadata, "create_all", lambda bind: None)
    monkeypatch.setattr(main, "upgrade_sqlite_schema", lambda bind: None)
    monkeypatch.setattr(main, "SessionLocal", EmptySession)
    monkeypatch.setattr(baseline, "seed_if_empty", lambda db, password: calls.append(f"seed:{password}"))
    monkeypatch.setattr(classifier, "load_classifier", lambda: None)
    monkeypatch.setattr(classifier, "train_classifier", lambda db: 0)
    monkeypatch.setattr(classifier, "train_synthetic_classifier", lambda: calls.append("train") or 3500)
    monkeypatch.setattr(main, "initialize_routing_settings", lambda db: calls.append("settings"))

    async def run_lifespan():
        async with main.lifespan(main.app):
            pass

    asyncio.run(run_lifespan())
    assert calls == ["seed:synthetic-demo-password", "train", "settings"]
