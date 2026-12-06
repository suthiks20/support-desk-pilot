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
    """Apply additive SQLite changes, or raise a clear re-seed error."""

    if database_engine.dialect.name != "sqlite":
        return

    additions = {
        "users": (
            ("is_team_lead", "BOOLEAN NOT NULL DEFAULT 0"),
            ("authority", "VARCHAR(80)"),
        ),
        "tickets": (
            ("channel", "VARCHAR(32) NOT NULL DEFAULT 'portal'"),
            ("scenario", "VARCHAR(32) NOT NULL DEFAULT 'baseline'"),
            ("is_urgent", "BOOLEAN NOT NULL DEFAULT 0"),
            ("device_info", "TEXT"),
            ("vpn_details", "TEXT"),
            ("clarifying_answer", "TEXT"),
            ("clarifying_asked_at", "DATETIME"),
            ("clarifying_answered_at", "DATETIME"),
            ("last_activity_at", "DATETIME"),
            ("status_update_message", "TEXT"),
        ),
        "routing_decisions": (("suggestions_json", "TEXT"),),
        "approval_requests": (
            ("context_summary", "TEXT"),
            ("authority", "VARCHAR(80)"),
        ),
        "routing_settings": (
            ("stuck_p75_override_hours", "FLOAT"),
            ("stuck_p90_override_hours", "FLOAT"),
            ("p_h", "FLOAT NOT NULL DEFAULT 0.80"),
            ("t_hours", "FLOAT NOT NULL DEFAULT 1.0"),
            ("d_hours", "FLOAT NOT NULL DEFAULT 10.0"),
            ("clarification_timeout_minutes", "INTEGER NOT NULL DEFAULT 120"),
            ("triage_weekly_capacity_minutes", "INTEGER NOT NULL DEFAULT 1200"),
            ("approval_at_creation_enabled", "BOOLEAN NOT NULL DEFAULT 1"),
            ("approval_swap_threshold_hours", "FLOAT NOT NULL DEFAULT 3.5"),
        ),
    }

    try:
        table_names = set(inspect(database_engine).get_table_names())
        with database_engine.begin() as connection:
            for table, columns_to_add in additions.items():
                if table not in table_names:
                    continue
                existing = {column["name"] for column in inspect(connection).get_columns(table)}
                for name, definition in columns_to_add:
                    if name not in existing:
                        connection.exec_driver_sql(
                            f"ALTER TABLE {table} ADD COLUMN {name} {definition}"
                        )

        with database_engine.connect() as connection:
            definition = connection.exec_driver_sql(
                "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'assignment_history'"
            ).scalar_one_or_none()
            if definition:
                supported_kinds = (
                    "rule", "model_high", "model_medium", "model_medium_clarified",
                    "model_medium_timeout", "triage_human", "employee_category",
                    "resolver_handoff", "consult", "employee_reopen", "legacy",
                )
                if not all(f"'{kind}'" in definition for kind in supported_kinds):
                    kinds_sql = ", ".join(f"'{kind}'" for kind in supported_kinds)
                    updated_definition = re.sub(
                        r"kind IN \([^)]*\)",
                        f"kind IN ({kinds_sql})",
                        definition,
                        count=1,
                    )
                    if updated_definition == definition:
                        raise RuntimeError(
                            "Cannot update assignment_history kind constraint; re-seed required"
                        )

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
                    columns = [
                        column["name"]
                        for column in inspect(connection).get_columns("assignment_history")
                    ]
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
    except Exception as exc:
        if "re-seed required" in str(exc):
            raise
        raise RuntimeError(
            f"SQLite compatibility migration failed; re-seed required: {exc}"
        ) from exc


def get_db() -> Generator[Session, None, None]:
    """Yield one database session per request."""

    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()