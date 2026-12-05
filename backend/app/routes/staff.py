"""Triage and resolver operations with role and team checks."""

import json
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session, joinedload

from app.database import get_db
from app.dependencies import require_roles
from app.models import AuditLog, RoutingDecision, Ticket, User
from app.services.triage import triage_capacity_state
from app.routes.common import load_ticket, serialize_staff_ticket
from app.schemas import StaffTicketResponse, TriageRouteRequest
from app.services.assignment import record_assignment
from app.services.stuck import flag_queue_tickets

router = APIRouter(prefix="/staff", tags=["staff workflows"])


@router.get("/triage/capacity")
def triage_capacity(
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("triage_agent", "admin")),
) -> dict[str, int]:
    """Return the current ISO-week liaison budget and overflow count."""

    return triage_capacity_state(db)


def _first_touch_events(db: Session, ticket_ids: list[int]) -> dict[int, datetime]:
    """Load first-touch audit events for a page of tickets in one query."""

    if not ticket_ids:
        return {}
    events = (
        db.query(AuditLog)
        .filter(
            AuditLog.event_type == "triage_first_touch",
            AuditLog.entity_type == "ticket",
            AuditLog.entity_id.in_([str(ticket_id) for ticket_id in ticket_ids]),
        )
        .order_by(AuditLog.created_at.asc())
        .all()
    )
    first_events: dict[int, datetime] = {}
    for event in events:
        first_events.setdefault(int(event.entity_id), event.created_at)
    return first_events


@router.get("/triage/queue", response_model=list[StaffTicketResponse])
def triage_queue(
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("triage_agent", "admin")),
) -> list[StaffTicketResponse]:
    """List low-confidence tickets with age timers and first-touch alerts."""

    tickets = (
        db.query(Ticket)
        .options(joinedload(Ticket.employee), joinedload(Ticket.approval_requests))
        .filter(Ticket.status == "triage")
        .order_by(Ticket.created_at.asc())
        .limit(200)
        .all()
    )
    first_touches = _first_touch_events(db, [ticket.id for ticket in tickets])
    stuck_flags = flag_queue_tickets(db, tickets, actor_user_id=user.id)
    return [
        serialize_staff_ticket(ticket, first_touches.get(ticket.id)).model_copy(update=stuck_flags[ticket.id])
        for ticket in tickets
    ]


@router.post("/triage/tickets/{ticket_id}/first-touch", response_model=StaffTicketResponse)
def record_first_touch(
    ticket_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("triage_agent", "admin")),
) -> StaffTicketResponse:
    """Record the first human contact on a low-confidence ticket."""

    ticket = load_ticket(db, ticket_id)
    if ticket.status != "triage":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Ticket is not waiting for triage")
    existing = _first_touch_events(db, [ticket.id]).get(ticket.id)
    if existing is None:
        ticket.first_touch_at = datetime.now(timezone.utc)
        db.add(
            AuditLog(
                actor_user_id=user.id,
                event_type="triage_first_touch",
                entity_type="ticket",
                entity_id=str(ticket.id),
                details_json=json.dumps({"actor_role": user.role}),
            )
        )
        db.commit()
        db.refresh(ticket)
    return serialize_staff_ticket(ticket, ticket.first_touch_at or existing)


@router.post("/triage/tickets/{ticket_id}/route", response_model=StaffTicketResponse)
def route_from_triage(
    ticket_id: int,
    payload: TriageRouteRequest,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("triage_agent", "admin")),
) -> StaffTicketResponse:
    """Assign a low-confidence ticket to a resolving team by human decision."""

    ticket = load_ticket(db, ticket_id)
    if ticket.status != "triage":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Ticket is no longer in triage")
    now = datetime.now(timezone.utc)
    old_team = ticket.resolving_team
    ticket.resolving_team = payload.team
    ticket.first_resolver_team = ticket.first_resolver_team or payload.team
    ticket.status = "assigned"
    ticket.updated_at = now
    record_assignment(db, ticket, payload.team, "triage_human", user.id, now)
    db.add(
        RoutingDecision(
            ticket_id=ticket.id,
            inputs_json=json.dumps({"from_team": old_team, "to_team": payload.team}),
            suggested_team=payload.team,
            confidence=ticket.confidence,
            confidence_band=ticket.confidence_band,
            decision_type="human_triage_route",
            overridden_by_user_id=user.id,
        )
    )
    db.add(
        AuditLog(
            actor_user_id=user.id,
            event_type="triage_route",
            entity_type="ticket",
            entity_id=str(ticket.id),
            details_json=json.dumps({"from_team": old_team, "to_team": payload.team}),
        )
    )
    db.commit()
    db.refresh(ticket)
    return serialize_staff_ticket(ticket)
