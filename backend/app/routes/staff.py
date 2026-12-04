"""Triage and resolver operations with role and team checks."""

import json
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session, joinedload

from app.database import get_db
from app.dependencies import require_roles
from app.models import AuditLog, RoutingDecision, Ticket, User
from app.schemas import (
    ResolveTicketRequest,
    ResolverRerouteRequest,
    StaffTicketResponse,
    TriageRouteRequest,
)

router = APIRouter(prefix="/staff", tags=["staff workflows"])
TRIAGE_FIRST_TOUCH_MINUTES = 60
ACTIVE_TICKET_STATUSES = ("assigned", "in_progress")


def _utc(value: datetime) -> datetime:
    """Normalize SQLite-naive timestamps for age calculations."""

    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


def _serialize_ticket(ticket: Ticket, first_touch_at: datetime | None = None) -> StaffTicketResponse:
    """Build a staff queue row with age and first-touch alert information."""

    now = datetime.now(timezone.utc)
    age_minutes = max(0, int((now - _utc(ticket.created_at)).total_seconds() // 60))
    approval_status = ticket.approval_requests[0].status if ticket.approval_requests else None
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
        resolution_code=ticket.resolution_code,
        experiment_arm=ticket.experiment_arm,
        confidence=ticket.confidence,
        confidence_band=ticket.confidence_band,
        approval_status=approval_status,
        created_at=ticket.created_at,
        updated_at=ticket.updated_at,
        age_minutes=age_minutes,
        first_touch_at=first_touch_at,
        first_touch_alert=first_touch_at is None and age_minutes >= TRIAGE_FIRST_TOUCH_MINUTES,
    )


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


def _load_ticket(db: Session, ticket_id: int) -> Ticket:
    """Load ticket relationships required by a staff workflow."""

    ticket = (
        db.query(Ticket)
        .options(joinedload(Ticket.employee), joinedload(Ticket.approval_requests))
        .filter(Ticket.id == ticket_id)
        .first()
    )
    if ticket is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Ticket not found")
    return ticket


def _assert_resolver_team(ticket: Ticket, user: User) -> None:
    """Ensure a resolver can act only on their team unless they are an admin."""

    if user.role != "admin" and user.team and ticket.resolving_team != user.team:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Ticket belongs to another resolver team")


@router.get("/triage/queue", response_model=list[StaffTicketResponse])
def triage_queue(
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("triage_agent", "admin")),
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
    return [_serialize_ticket(ticket, first_touches.get(ticket.id)) for ticket in tickets]


@router.post("/triage/tickets/{ticket_id}/first-touch", response_model=StaffTicketResponse)
def record_first_touch(
    ticket_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("triage_agent", "admin")),
) -> StaffTicketResponse:
    """Record that a human triage agent has made first contact on a ticket."""

    ticket = _load_ticket(db, ticket_id)
    if ticket.status != "triage":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Ticket is not waiting for triage")
    existing = _first_touch_events(db, [ticket.id]).get(ticket.id)
    if existing is None:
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
        existing = _first_touch_events(db, [ticket.id]).get(ticket.id)
    return _serialize_ticket(ticket, existing)


@router.post("/triage/tickets/{ticket_id}/route", response_model=StaffTicketResponse)
def route_from_triage(
    ticket_id: int,
    payload: TriageRouteRequest,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("triage_agent", "admin")),
) -> StaffTicketResponse:
    """Assign a low-confidence ticket to a resolving team by human decision."""

    ticket = _load_ticket(db, ticket_id)
    if ticket.status != "triage":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Ticket is no longer in triage")
    now = datetime.now(timezone.utc)
    old_team = ticket.resolving_team
    ticket.resolving_team = payload.team
    ticket.first_resolver_team = ticket.first_resolver_team or payload.team
    ticket.status = "assigned"
    ticket.updated_at = now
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
    return _serialize_ticket(ticket)


@router.get("/resolver/queue", response_model=list[StaffTicketResponse])
def resolver_queue(
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("resolver", "admin")),
) -> list[StaffTicketResponse]:
    """List open tickets assigned to the resolver's team, including flagged tickets."""

    query = (
        db.query(Ticket)
        .options(joinedload(Ticket.employee), joinedload(Ticket.approval_requests))
        .filter(Ticket.status.in_(ACTIVE_TICKET_STATUSES))
    )
    if user.role != "admin" and user.team:
        query = query.filter(Ticket.resolving_team == user.team)
    tickets = query.order_by(Ticket.updated_at.asc()).limit(200).all()
    return [_serialize_ticket(ticket) for ticket in tickets]


@router.post("/resolver/tickets/{ticket_id}/start", response_model=StaffTicketResponse)
def start_work(
    ticket_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("resolver", "admin")),
) -> StaffTicketResponse:
    """Mark an assigned ticket as actively being worked by its resolving team."""

    ticket = _load_ticket(db, ticket_id)
    _assert_resolver_team(ticket, user)
    if ticket.status not in ACTIVE_TICKET_STATUSES:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Ticket is not open for resolver work")
    ticket.status = "in_progress"
    ticket.updated_at = datetime.now(timezone.utc)
    db.add(
        AuditLog(
            actor_user_id=user.id,
            event_type="ticket_work_started",
            entity_type="ticket",
            entity_id=str(ticket.id),
            details_json=json.dumps({"team": ticket.resolving_team}),
        )
    )
    db.commit()
    db.refresh(ticket)
    return _serialize_ticket(ticket)


@router.post("/resolver/tickets/{ticket_id}/reroute", response_model=StaffTicketResponse)
def reroute_flagged_ticket(
    ticket_id: int,
    payload: ResolverRerouteRequest,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("resolver", "admin")),
) -> StaffTicketResponse:
    """Allow a resolver to override a medium-confidence team suggestion."""

    ticket = _load_ticket(db, ticket_id)
    _assert_resolver_team(ticket, user)
    if ticket.confidence_band != "medium" or ticket.status not in ACTIVE_TICKET_STATUSES:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Only open medium-confidence tickets can be re-routed")
    old_team = ticket.resolving_team
    ticket.resolving_team = payload.team
    ticket.status = "assigned"
    ticket.updated_at = datetime.now(timezone.utc)
    db.add(
        RoutingDecision(
            ticket_id=ticket.id,
            inputs_json=json.dumps({"from_team": old_team, "to_team": payload.team, "note": payload.note}),
            suggested_team=payload.team,
            confidence=ticket.confidence,
            confidence_band=ticket.confidence_band,
            decision_type="resolver_override",
            overridden_by_user_id=user.id,
        )
    )
    db.add(
        AuditLog(
            actor_user_id=user.id,
            event_type="resolver_reroute",
            entity_type="ticket",
            entity_id=str(ticket.id),
            details_json=json.dumps({"from_team": old_team, "to_team": payload.team, "note": payload.note}),
        )
    )
    db.commit()
    db.refresh(ticket)
    return _serialize_ticket(ticket)


@router.post("/resolver/tickets/{ticket_id}/close", response_model=StaffTicketResponse)
def close_ticket(
    ticket_id: int,
    payload: ResolveTicketRequest,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("resolver", "admin")),
) -> StaffTicketResponse:
    """Close a ticket and record its closing team as the ground-truth label."""

    ticket = _load_ticket(db, ticket_id)
    _assert_resolver_team(ticket, user)
    if ticket.status not in ACTIVE_TICKET_STATUSES:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Ticket is not open")
    if any(request.status == "pending" for request in ticket.approval_requests):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="A human approval decision is still pending")
    now = datetime.now(timezone.utc)
    ticket.status = "closed"
    ticket.closing_team = ticket.resolving_team or user.team or "Unassigned"
    ticket.resolution_code = payload.resolution_code
    ticket.closed_at = now
    ticket.updated_at = now
    db.add(
        AuditLog(
            actor_user_id=user.id,
            event_type="ticket_closed",
            entity_type="ticket",
            entity_id=str(ticket.id),
            details_json=json.dumps(
                {"closing_team": ticket.closing_team, "resolution_code": payload.resolution_code, "note": payload.note}
            ),
        )
    )
    db.commit()
    db.refresh(ticket)
    return _serialize_ticket(ticket)