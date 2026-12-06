"""SQLAlchemy engine, session, and declarative base."""

from collections.abc import Generator
import re

from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import get_settings


class Base(DeclarativeBase):
    """Base class for persisted application models."""


def build_engine(database_url: str | None = None):
    """Create an engine with SQLite's thread check disabled for API requests."""

    url = database_url or get_settings().database_url
    connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
    engine_options = {"connect_args": connect_args, "pool_pre_ping": True}
    if url in {"sqlite://", "sqlite:///:memory:"}:
        engine_options["poolclass"] = StaticPool
    return create_engine(url, **engine_options)


engine = build_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def upgrade_sqlite_schema(database_engine=engine) -> None:
    """Apply the additive SQLite changes that create_all cannot perform."""

    if database_engine.dialect.name != "sqlite":
        return

    inspector = inspect(database_engine)
    with database_engine.begin() as connection:
        if "tickets" in inspector.get_table_names():
            ticket_columns = {column["name"] for column in inspector.get_columns("tickets")}
            ticket_additions = (
                ("is_urgent", "BOOLEAN NOT NULL DEFAULT 0"),
                ("device_info", "TEXT"),
                ("vpn_details", "TEXT"),
                ("clarifying_answer", "TEXT"),
                ("clarifying_asked_at", "DATETIME"),
                ("clarifying_answered_at", "DATETIME"),
                ("last_activity_at", "DATETIME"),
                ("status_update_message", "TEXT"),
            )
            for name, definition in ticket_additions:
                if name not in ticket_columns:
                    connection.exec_driver_sql(f"ALTER TABLE tickets ADD COLUMN {name} {definition}")
        if "routing_decisions" in inspector.get_table_names():
            decision_columns = {column["name"] for column in inspector.get_columns("routing_decisions")}
            if "suggestions_json" not in decision_columns:
                connection.exec_driver_sql("ALTER TABLE routing_decisions ADD COLUMN suggestions_json TEXT")
        if "approval_requests" in inspector.get_table_names():
            approval_columns = {column["name"] for column in inspector.get_columns("approval_requests")}
            for name, definition in (("context_summary", "TEXT"), ("authority", "VARCHAR(80)")):
                if name not in approval_columns:
                    connection.exec_driver_sql(f"ALTER TABLE approval_requests ADD COLUMN {name} {definition}")
        if "users" in inspector.get_table_names():
            user_columns = {column["name"] for column in inspector.get_columns("users")}
            if "is_team_lead" not in user_columns:
                connection.exec_driver_sql("ALTER TABLE users ADD COLUMN is_team_lead BOOLEAN NOT NULL DEFAULT 0")
            if "authority" not in user_columns:
                connection.exec_driver_sql("ALTER TABLE users ADD COLUMN authority VARCHAR(80)")
    if "routing_settings" in inspector.get_table_names():
        existing = {column["name"] for column in inspector.get_columns("routing_settings")}
        with database_engine.begin() as connection:
            for name in (
                "stuck_p75_override_hours",
                "stuck_p90_override_hours",
                "p_h",
                "t_hours",
                "d_hours",
                "clarification_timeout_minutes",
                "triage_weekly_capacity_minutes",
                "approval_at_creation_enabled",
                "approval_swap_threshold_hours",
            ):
                if name not in existing:
                    if name == "p_h":
                        definition = "FLOAT NOT NULL DEFAULT 0.80"
                    elif name in {"t_hours", "d_hours"}:
                        definition = "FLOAT NOT NULL DEFAULT " + ("1.0" if name == "t_hours" else "10.0")
                    elif name in {"clarification_timeout_minutes", "triage_weekly_capacity_minutes"}:
                        definition = "INTEGER NOT NULL DEFAULT " + ("120" if name == "clarification_timeout_minutes" else "1200")
                    elif name == "approval_at_creation_enabled":
                        definition = "BOOLEAN NOT NULL DEFAULT 1"
                    elif name == "approval_swap_threshold_hours":
                        definition = "FLOAT NOT NULL DEFAULT 3.5"
                    else:
                        definition = "FLOAT"
                    connection.exec_driver_sql(f"ALTER TABLE routing_settings ADD COLUMN {name} {definition}")

    with database_engine.connect() as connection:
        definition = connection.exec_driver_sql(
            "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'assignment_history'"
        ).scalar_one_or_none()
        if not definition or "'model_medium_clarified'" in definition:
            return

        updated_definition = re.sub(
            r"kind IN \([^)]*\)",
            "kind IN ('rule', 'model_high', 'model_medium', 'model_medium_clarified', "
            "'model_medium_timeout', 'triage_human', 'employee_category', "
            "'resolver_handoff', 'consult', 'employee_reopen', 'legacy')",
            definition,
            count=1,
        )
        if updated_definition == definition:
            raise RuntimeError("Cannot migrate assignment_history kind constraint")

        indexes = connection.exec_driver_sql(
            "SELECT sql FROM sqlite_master WHERE type = 'index' "
            "AND tbl_name = 'assignment_history' AND sql IS NOT NULL"
        ).scalars().all()
        new_table_definition = re.sub(
            r"^CREATE TABLE\s+assignment_history\b",
            "CREATE TABLE assignment_history_new",
            updated_definition,
            count=1,
            flags=re.IGNORECASE,
        )
        columns = [column["name"] for column in inspect(connection).get_columns("assignment_history")]
        quoted_columns = ", ".join(f'"{column}"' for column in columns)

        connection.exec_driver_sql("PRAGMA foreign_keys = OFF")
        connection.commit()
        try:
            with connection.begin():
                connection.exec_driver_sql(new_table_definition)
                connection.exec_driver_sql(
                    f"INSERT INTO assignment_history_new ({quoted_columns}) "
                    f"SELECT {quoted_columns} FROM assignment_history"
                )
                connection.exec_driver_sql("DROP TABLE assignment_history")
                connection.exec_driver_sql(
                    "ALTER TABLE assignment_history_new RENAME TO assignment_history"
                )
                for index_definition in indexes:
                    connection.exec_driver_sql(index_definition)
        finally:
            connection.exec_driver_sql("PRAGMA foreign_keys = ON")
            connection.commit()


def get_db() -> Generator[Session, None, None]:
    """Yield one database session per request."""

    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()