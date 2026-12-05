"""Shared staff ticket loading, authorization, and serialization helpers."""

from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy.orm import Session, joinedload

from app.models import Ticket, User
from app.services.approvals import ticket_action_type
from app.schemas import StaffTicketResponse
import json


def load_ticket(db: Session, ticket_id: int) -> Ticket:
    """Load a ticket and the employee/approval relationships used in staff views."""

    ticket = (
        db.query(Ticket)
        .options(joinedload(Ticket.employee), joinedload(Ticket.approval_requests))
        .filter(Ticket.id == ticket_id)
        .first()
    )
    if ticket is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Ticket not found")
    return ticket


def assert_resolver_team(ticket: Ticket, user: User) -> None:
    """Require resolvers to own the current team; admins may act on any team."""

    if user.role != "admin" and (not user.team or ticket.resolving_team != user.team):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Ticket belongs to another resolver team")


def serialize_staff_ticket(ticket: Ticket, first_touch_at: datetime | None = None) -> StaffTicketResponse:
    """Build a staff queue row with age and the first-touch alert."""

    now = datetime.now(timezone.utc)
    created_at = ticket.created_at.replace(tzinfo=timezone.utc) if ticket.created_at.tzinfo is None else ticket.created_at
    age_minutes = max(0, int((now - created_at).total_seconds() // 60))
    approval_status = ticket.approval_requests[0].status if ticket.approval_requests else None
    decision = ticket.routing_decisions[-1] if ticket.routing_decisions else None
    suggestions = json.loads(decision.suggestions_json) if decision and decision.suggestions_json else []
    effective_touch = first_touch_at or ticket.first_touch_at
    return StaffTicketResponse(
        id=ticket.id,
        employee_name=ticket.employee.display_name,
        category=ticket.category,
        title=ticket.title,
        description=ticket.description,
        status=ticket.status,
        assigned_team=ticket.resolving_team,
        first_resolver_team=ticket.first_resolver_team,
        closing_team=ticket.closing_team,
        fixed_by_team=ticket.fixed_by_team,
        resolution_code=ticket.resolution_code,
        experiment_arm=ticket.experiment_arm,
        confidence=ticket.confidence,
        confidence_band=ticket.confidence_band,
        approval_status=approval_status,
        action_type=ticket_action_type(ticket),
        created_at=ticket.created_at,
        updated_at=ticket.updated_at,
        age_minutes=age_minutes,
        first_touch_at=effective_touch,
        first_touch_alert=ticket.status == "triage" and effective_touch is None and age_minutes >= 60,
        suggestions=suggestions,
        is_urgent=ticket.is_urgent,
    )