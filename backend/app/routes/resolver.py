"""Team-owned resolver queue, hand-off, override, start, and close operations."""

import json
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session, joinedload

from app.database import get_db
from app.dependencies import require_roles
from app.models import ApprovalRequest, AssignmentHistory, AuditLog, RoutingDecision, RoutingSettings, Ticket, User
from app.routes.common import assert_resolver_team, load_ticket, serialize_staff_ticket
from app.routes.employee import sweep_clarification_timeouts
from app.schemas import (
    ResolveTicketRequest,
    ApprovalResponse,
    StatusUpdateRequest,
    ResolverHandoffRequest,
    ResolverConsultRequest,
    ResolverRerouteRequest,
    StaffTicketResponse,
)
from app.services.assignment import apply_resolver_handoff
from app.services.approvals import create_approval_request
from app.services.stuck import flag_queue_tickets

router = APIRouter(prefix="/staff/resolver", tags=["resolver workflows"])
ACTIVE_TICKET_STATUSES = ("assigned", "in_progress")


@router.get("/queue", response_model=list[StaffTicketResponse])
def resolver_queue(
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("resolver", "admin")),
) -> list[StaffTicketResponse]:
    """List open tickets assigned to the resolver's team, including flagged tickets."""

    sweep_clarification_timeouts(db)
    query = (
        db.query(Ticket)
        .options(joinedload(Ticket.employee), joinedload(Ticket.approval_requests))
        .filter(Ticket.status.in_((*ACTIVE_TICKET_STATUSES, "clarifying")))
    )
    if user.role != "admin":
        if not user.team:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Resolver account has no assigned team")
        query = query.filter(Ticket.resolving_team == user.team)
    tickets = query.order_by(Ticket.updated_at.asc()).limit(200).all()
    stuck_flags = flag_queue_tickets(db, tickets, actor_user_id=user.id)
    return [
        serialize_staff_ticket(ticket).model_copy(update=stuck_flags[ticket.id])
        for ticket in tickets
    ]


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


@router.post("/tickets/{ticket_id}/consult", response_model=StaffTicketResponse)
def log_consult(
    ticket_id: int,
    payload: ResolverConsultRequest,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("resolver", "admin")),
) -> StaffTicketResponse:
    """Log a wrong-team consult without changing the ticket owner or status."""

    ticket = load_ticket(db, ticket_id)
    assert_resolver_team(ticket, user)
    if ticket.status not in ACTIVE_TICKET_STATUSES:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Ticket is not open for a consult")
    now = datetime.now(timezone.utc)
    db.add(
        AssignmentHistory(
            ticket_id=ticket.id,
            team=payload.team,
            kind="consult",
            source_user_id=user.id,
            assigned_at=now,
            ended_at=now,
        )
    )
    ticket.updated_at = now
    db.add(
        AuditLog(
            actor_user_id=user.id,
            event_type="resolver_consult",
            entity_type="ticket",
            entity_id=str(ticket.id),
            details_json=json.dumps({"consult_team": payload.team, "note": payload.note}),
        )
    )
    db.commit()
    db.refresh(ticket)
    return serialize_staff_ticket(ticket)


@router.post("/tickets/{ticket_id}/status-update", response_model=StaffTicketResponse)
def status_update(
    ticket_id: int,
    payload: StatusUpdateRequest,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("resolver", "admin")),
) -> StaffTicketResponse:
    """Post a resolver status update and reset last ticket activity."""

    ticket = load_ticket(db, ticket_id)
    assert_resolver_team(ticket, user)
    if ticket.status not in ACTIVE_TICKET_STATUSES:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Ticket is not open")
    now = datetime.now(timezone.utc)
    ticket.status_update_message = payload.message
    ticket.last_activity_at = now
    ticket.updated_at = now
    db.add(
        AuditLog(
            actor_user_id=user.id,
            event_type="resolver_status_update",
            entity_type="ticket",
            entity_id=str(ticket.id),
            details_json=json.dumps({"message": payload.message}),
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


@router.post("/tickets/{ticket_id}/request-approval", response_model=ApprovalResponse)
def request_control_approval(
    ticket_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("resolver", "admin")),
) -> ApprovalResponse:
    """Let a resolver request human approval after accepting a control ticket."""

    ticket = load_ticket(db, ticket_id)
    assert_resolver_team(ticket, user)
    settings = db.get(RoutingSettings, 1)
    if ticket.experiment_arm != "control" and (settings is None or settings.approval_at_creation_enabled):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Treatment approval is decided at ticket creation")
    if ticket.status != "in_progress":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Start work before requesting approval")
    if ticket.approval_requests:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="An approval request already exists")
    request = create_approval_request(db, ticket)
    if request is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="No privileged or unknown action was detected")
    db.flush()
    db.add(
        AuditLog(
            actor_user_id=user.id,
            event_type="approval_requested",
            entity_type="approval_request",
            entity_id=str(request.id),
            details_json=json.dumps({"ticket_id": ticket.id, "action_type": request.action_type}),
        )
    )
    db.commit()
    return ApprovalResponse(
        id=request.id,
        ticket_id=ticket.id,
        employee_name=ticket.employee.display_name,
        ticket_title=ticket.title,
        action_type=request.action_type,
        status=request.status,
        requested_at=request.requested_at,
        decided_at=request.decided_at,
        decision_note=request.decision_note,
    )