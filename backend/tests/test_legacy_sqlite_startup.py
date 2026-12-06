"""Compatibility coverage for the database schema shipped at commit 888b553."""

import asyncio
from types import SimpleNamespace

from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import sessionmaker

from app import classifier, main
from app.classifier import MODEL_VERSION
from app.models import ApprovalRequest, RoutingDecision, RoutingSettings, Ticket, User


def _create_888b553_schema(engine):
    """Create the pre-routing-governance tables from the historical schema."""

    with engine.begin() as connection:
        connection.exec_driver_sql(
            "CREATE TABLE users (id INTEGER PRIMARY KEY, username VARCHAR(80), "
            "employee_id VARCHAR(80), display_name VARCHAR(120), role VARCHAR(32), "
            "team VARCHAR(80), password_hash VARCHAR(255), active BOOLEAN, created_at DATETIME)"
        )
        connection.exec_driver_sql(
            "CREATE TABLE tickets (id INTEGER PRIMARY KEY, employee_user_id INTEGER, "
            "category VARCHAR(40), title VARCHAR(180), description TEXT, need_answer TEXT, "
            "affected_answer TEXT, blocked_answer VARCHAR(40), experiment_arm VARCHAR(16), "
            "status VARCHAR(32), resolving_team VARCHAR(80), first_resolver_team VARCHAR(80), "
            "closing_team VARCHAR(80), fixed_by_team VARCHAR(80), resolution_code VARCHAR(80), "
            "confidence FLOAT, confidence_band VARCHAR(16), synthetic BOOLEAN, created_at DATETIME, "
            "updated_at DATETIME, started_at DATETIME, closed_at DATETIME, first_touch_at DATETIME, "
            "access_request_confirmed BOOLEAN, approval_requested_at DATETIME, "
            "approval_decided_at DATETIME, csat_score INTEGER, csat_at DATETIME, reopened_at DATETIME, "
            "parent_ticket_id INTEGER, channel VARCHAR(32), scenario VARCHAR(32))"
        )
        connection.exec_driver_sql(
            "CREATE TABLE routing_settings (id INTEGER PRIMARY KEY, high_threshold FLOAT NOT NULL, "
            "medium_threshold FLOAT NOT NULL, shadow_mode BOOLEAN NOT NULL, "
            "stuck_p75_override_hours FLOAT, stuck_p90_override_hours FLOAT, "
            "updated_by_user_id INTEGER, updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP)"
        )
        connection.exec_driver_sql(
            "CREATE TABLE routing_decisions (id INTEGER PRIMARY KEY, ticket_id INTEGER, "
            "inputs_json TEXT, model_version VARCHAR(80), suggested_team VARCHAR(80), "
            "confidence FLOAT, confidence_band VARCHAR(16), decision_type VARCHAR(32), "
            "overridden_by_user_id INTEGER, created_at DATETIME)"
        )
        connection.exec_driver_sql(
            "CREATE TABLE approval_requests (id INTEGER PRIMARY KEY, ticket_id INTEGER, "
            "action_type VARCHAR(80), status VARCHAR(24), requested_at DATETIME, decided_at DATETIME, "
            "decided_by_user_id INTEGER, decision_note TEXT)"
        )
        connection.exec_driver_sql(
            "CREATE TABLE assignment_history (id INTEGER PRIMARY KEY, ticket_id INTEGER, "
            "team VARCHAR(80), kind VARCHAR(32) NOT NULL, source_user_id INTEGER, "
            "assigned_at DATETIME, ended_at DATETIME, CONSTRAINT ck_assignment_history_kind "
            "CHECK (kind IN ('rule', 'model_high', 'model_medium', 'triage_human', "
            "'employee_category', 'resolver_handoff', 'employee_reopen', 'legacy')))"
        )
        connection.exec_driver_sql(
            "INSERT INTO users (id, username, display_name, role, password_hash, active) "
            "VALUES (1, 'legacy_user', 'Legacy User', 'employee', 'hash', 1)"
        )
        connection.exec_driver_sql(
            "INSERT INTO tickets (id, employee_user_id, category, title, description, "
            "experiment_arm, status, synthetic, created_at, updated_at, channel, scenario) "
            "VALUES (1, 1, 'VPN access', 'Legacy ticket', 'Synthetic legacy request', "
            "'control', 'closed', 1, '2026-01-01', '2026-01-01', 'portal', 'baseline')"
        )


def test_app_startup_migrates_888b553_sqlite_schema(monkeypatch):
    """Start the app on the old schema and query every table with added columns."""

    engine = create_engine("sqlite://")
    _create_888b553_schema(engine)
    session_factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    artifact = {
        "version": MODEL_VERSION,
        "metrics": {
            "threshold_sweep": [],
            "thresholds": {"high": 0.8, "medium": 0.7},
        },
    }
    monkeypatch.setattr(main, "engine", engine)
    monkeypatch.setattr(main, "SessionLocal", session_factory)
    monkeypatch.setattr(
        main,
        "get_settings",
        lambda: SimpleNamespace(auto_seed=False, demo_password=None),
    )
    monkeypatch.setattr(classifier, "load_classifier", lambda: artifact)

    async def start_application():
        async with main.lifespan(main.app):
            with session_factory() as db:
                assert db.query(User).one().is_team_lead is False
                ticket = db.query(Ticket).one()
                assert ticket.scenario == "baseline"
                assert ticket.is_urgent is False
                assert db.query(RoutingDecision).count() == 0
                assert db.query(ApprovalRequest).count() == 0
                settings = db.get(RoutingSettings, 1)
                assert settings is not None
                assert (settings.p_h, settings.t_hours, settings.d_hours) == (0.8, 1.0, 10.0)

    asyncio.run(start_application())

    with engine.connect() as connection:
        assert {
            "device_info", "vpn_details", "clarifying_answer", "clarifying_asked_at",
            "clarifying_answered_at", "last_activity_at", "status_update_message",
        } <= {column["name"] for column in inspect(connection).get_columns("tickets")}
        assert {"context_summary", "authority"} <= {
            column["name"] for column in inspect(connection).get_columns("approval_requests")
        }
        assert "suggestions_json" in {
            column["name"] for column in inspect(connection).get_columns("routing_decisions")
        }
    engine.dispose()
