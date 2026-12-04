"""Persistent entities used by the support-desk pilot."""

from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class User(Base):
    """An authenticated employee or support-desk operator."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    employee_id: Mapped[str | None] = mapped_column(String(80), unique=True, index=True)
    display_name: Mapped[str] = mapped_column(String(120))
    role: Mapped[str] = mapped_column(String(32), index=True)
    team: Mapped[str | None] = mapped_column(String(80), nullable=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    tickets: Mapped[list["Ticket"]] = relationship(back_populates="employee")


class Ticket(Base):
    """A synthetic or pilot support request and its eventual outcome."""

    __tablename__ = "tickets"

    id: Mapped[int] = mapped_column(primary_key=True)
    employee_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    category: Mapped[str] = mapped_column(String(40), index=True)
    title: Mapped[str] = mapped_column(String(180))
    description: Mapped[str] = mapped_column(Text)
    need_answer: Mapped[str | None] = mapped_column(Text, nullable=True)
    affected_answer: Mapped[str | None] = mapped_column(Text, nullable=True)
    blocked_answer: Mapped[str | None] = mapped_column(String(40), nullable=True)
    experiment_arm: Mapped[str] = mapped_column(String(16), index=True)
    status: Mapped[str] = mapped_column(String(32), default="new", index=True)
    resolving_team: Mapped[str | None] = mapped_column(String(80), nullable=True, index=True)
    first_resolver_team: Mapped[str | None] = mapped_column(String(80), nullable=True)
    closing_team: Mapped[str | None] = mapped_column(String(80), nullable=True)
    resolution_code: Mapped[str | None] = mapped_column(String(80), nullable=True)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    confidence_band: Mapped[str | None] = mapped_column(String(16), nullable=True)
    synthetic: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    employee: Mapped[User] = relationship(back_populates="tickets")
    routing_decisions: Mapped[list["RoutingDecision"]] = relationship(back_populates="ticket")
    approval_requests: Mapped[list["ApprovalRequest"]] = relationship(back_populates="ticket")


class RoutingDecision(Base):
    """An immutable record of a rule or model routing decision."""

    __tablename__ = "routing_decisions"

    id: Mapped[int] = mapped_column(primary_key=True)
    ticket_id: Mapped[int] = mapped_column(ForeignKey("tickets.id"), index=True)
    inputs_json: Mapped[str] = mapped_column(Text)
    model_version: Mapped[str | None] = mapped_column(String(80), nullable=True)
    suggested_team: Mapped[str] = mapped_column(String(80))
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    confidence_band: Mapped[str | None] = mapped_column(String(16), nullable=True)
    decision_type: Mapped[str] = mapped_column(String(32))
    overridden_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    ticket: Mapped[Ticket] = relationship(back_populates="routing_decisions")


class ApprovalRequest(Base):
    """Human approval state for requests that could change access or settings."""

    __tablename__ = "approval_requests"

    id: Mapped[int] = mapped_column(primary_key=True)
    ticket_id: Mapped[int] = mapped_column(ForeignKey("tickets.id"), index=True)
    action_type: Mapped[str] = mapped_column(String(80))
    status: Mapped[str] = mapped_column(String(24), default="pending", index=True)
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    decided_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    decision_note: Mapped[str | None] = mapped_column(Text, nullable=True)

    ticket: Mapped[Ticket] = relationship(back_populates="approval_requests")


class AuditLog(Base):
    """Append-only audit event for privileged or operational changes."""

    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    actor_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    event_type: Mapped[str] = mapped_column(String(80), index=True)
    entity_type: Mapped[str] = mapped_column(String(80))
    entity_id: Mapped[str] = mapped_column(String(80))
    details_json: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class RoutingSettings(Base):
    """Admin-managed confidence thresholds used by future treatment routes."""

    __tablename__ = "routing_settings"

    id: Mapped[int] = mapped_column(primary_key=True, default=1)
    high_threshold: Mapped[float] = mapped_column(Float, default=0.90)
    medium_threshold: Mapped[float] = mapped_column(Float, default=0.75)
    updated_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())