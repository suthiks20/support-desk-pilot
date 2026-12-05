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
    if "routing_settings" in inspector.get_table_names():
        existing = {column["name"] for column in inspector.get_columns("routing_settings")}
        with database_engine.begin() as connection:
            for name in ("stuck_p75_override_hours", "stuck_p90_override_hours"):
                if name not in existing:
                    connection.exec_driver_sql(f"ALTER TABLE routing_settings ADD COLUMN {name} FLOAT")

    with database_engine.connect() as connection:
        definition = connection.exec_driver_sql(
            "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'assignment_history'"
        ).scalar_one_or_none()
        if not definition or "'employee_reopen'" in definition:
            return

        updated_definition = re.sub(
            r"('resolver_handoff'\s*,\s*)'legacy'",
            r"\1'consult', 'employee_reopen', 'legacy'",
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