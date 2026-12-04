"""Team-owned resolver queue, hand-off, override, start, and close operations."""

import json
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session, joinedload

from app.database import get_db
from app.dependencies import require_roles
from app.models import AssignmentHistory, AuditLog, RoutingDecision, Ticket, User
from app.routes.common import assert_resolver_team, load_ticket, serialize_staff_ticket
from app.schemas import (
    ResolveTicketRequest,
    ResolverHandoffRequest,
    ResolverRerouteRequest,
    StaffTicketResponse,
)
from app.services.assignment import apply_resolver_handoff

router = APIRouter(prefix="/staff/resolver", tags=["resolver workflows"])
ACTIVE_TICKET_STATUSES = ("assigned", "in_progress")


@router.get("/queue", response_model=list[StaffTicketResponse])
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
    if user.role != "admin":
        if not user.team:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Resolver account has no assigned team")
        query = query.filter(Ticket.resolving_team == user.team)
    tickets = query.order_by(Ticket.updated_at.asc()).limit(200).all()
    return [serialize_staff_ticket(ticket) for ticket in tickets]


@router.post("/tickets/{ticket_id}/start", response_model=StaffTicketResponse)
def start_work(
    ticket_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("resolver", "admin")),
) -> StaffTicketResponse:
    """Mark an assigned ticket as actively being worked by its resolving team."""

    ticket = load_ticket(db, ticket_id)
    assert_resolver_team(ticket, user)
    if ticket.status not in ACTIVE_TICKET_STATUSES:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Ticket is not open for resolver work")
    now = datetime.now(timezone.utc)
    ticket.status = "in_progress"
    ticket.started_at = ticket.started_at or now
    ticket.updated_at = now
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
    return serialize_staff_ticket(ticket)


@router.post("/tickets/{ticket_id}/handoff", response_model=StaffTicketResponse)
def handoff_ticket(
    ticket_id: int,
    payload: ResolverHandoffRequest,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("resolver", "admin")),
) -> StaffTicketResponse:
    """Hand off an open ticket from the resolver's team to any permitted team."""

    ticket = load_ticket(db, ticket_id)
    assert_resolver_team(ticket, user)
    if ticket.status not in ACTIVE_TICKET_STATUSES:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Ticket is not open for hand-off")
    if payload.team == ticket.resolving_team:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Choose a different destination team")
    old_team = ticket.resolving_team
    now = datetime.now(timezone.utc)
    apply_resolver_handoff(db, ticket, payload.team, user.id, payload.reason, now)
    db.add(
        AuditLog(
            actor_user_id=user.id,
            event_type="resolver_handoff",
            entity_type="ticket",
            entity_id=str(ticket.id),
            details_json=json.dumps({"from_team": old_team, "to_team": payload.team, "reason": payload.reason}),
        )
    )
    db.commit()
    db.refresh(ticket)
    return serialize_staff_ticket(ticket)


@router.post("/tickets/{ticket_id}/reroute", response_model=StaffTicketResponse)
def reroute_flagged_ticket(
    ticket_id: int,
    payload: ResolverRerouteRequest,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("resolver", "admin")),
) -> StaffTicketResponse:
    """Use the common hand-off service as the medium-band one-click override."""

    ticket = load_ticket(db, ticket_id)
    assert_resolver_team(ticket, user)
    if ticket.confidence_band != "medium" or ticket.status not in ACTIVE_TICKET_STATUSES:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Only open medium-confidence tickets can be re-routed")
    if payload.team == ticket.resolving_team:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Choose a different destination team")
    old_team = ticket.resolving_team
    now = datetime.now(timezone.utc)
    apply_resolver_handoff(db, ticket, payload.team, user.id, payload.note, now)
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
    return serialize_staff_ticket(ticket)


@router.post("/tickets/{ticket_id}/close", response_model=StaffTicketResponse)
def close_ticket(
    ticket_id: int,
    payload: ResolveTicketRequest,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("resolver", "admin")),
) -> StaffTicketResponse:
    """Close a ticket and store the actual closing team as ground truth."""

    ticket = load_ticket(db, ticket_id)
    assert_resolver_team(ticket, user)
    if ticket.status not in ACTIVE_TICKET_STATUSES:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Ticket is not open")
    if any(request.status == "pending" for request in ticket.approval_requests):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="A human approval decision is still pending")
    fixed_by_team = user.team if user.role == "resolver" else ticket.resolving_team
    if not fixed_by_team:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Ticket has no resolving team")
    now = datetime.now(timezone.utc)
    for assignment in db.query(AssignmentHistory).filter(
        AssignmentHistory.ticket_id == ticket.id,
        AssignmentHistory.ended_at.is_(None),
    ):
        assignment.ended_at = now
    ticket.status = "closed"
    ticket.fixed_by_team = fixed_by_team
    ticket.closing_team = fixed_by_team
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
                {"fixed_by_team": fixed_by_team, "resolution_code": payload.resolution_code, "note": payload.note}
            ),
        )
    )
    db.commit()
    db.refresh(ticket)
    return serialize_staff_ticket(ticket)