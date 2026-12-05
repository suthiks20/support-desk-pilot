"""Employee-owned intake, feedback, and reopen operations."""

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import require_roles
from app.experiment import stable_arm
from app.models import AuditLog, IntakeEvent, RoutingSettings, Ticket, User
from app.schemas import ClarifyRequest, CSATRequest, EmployeeFeedbackResponse, IntakeStartResponse
from app.services.assignment import record_assignment
from app.classifier import predict_team
from app.ml.text import build_routing_text

router = APIRouter(tags=["employee ticket workflows"])


def resolve_clarification_timeout(
    db: Session,
    ticket: Ticket,
    now: datetime | None = None,
    commit: bool = True,
) -> bool:
    """Resolve one expired clarification to the current best guess."""

    if ticket.status != "clarifying" or ticket.clarifying_asked_at is None:
        return False
    timestamp = now or datetime.now(timezone.utc)
    asked_at = ticket.clarifying_asked_at
    if asked_at.tzinfo is None:
        asked_at = asked_at.replace(tzinfo=timezone.utc)
    settings = db.get(RoutingSettings, 1)
    timeout_minutes = settings.clarification_timeout_minutes if settings else 120
    if timestamp - asked_at < timedelta(minutes=timeout_minutes):
        return False
    ticket.status = "assigned"
    ticket.clarifying_answered_at = timestamp
    ticket.updated_at = timestamp
    ticket.status_update_message = "The clarification window expired; your best suggested team is handling the request."
    record_assignment(db, ticket, ticket.resolving_team, "model_medium_timeout", None, timestamp)
    if commit:
        db.commit()
    return True


def sweep_clarification_timeouts(db: Session, now: datetime | None = None) -> int:
    """Resolve all expired clarification tickets and return the number changed."""

    timestamp = now or datetime.now(timezone.utc)
    tickets = db.query(Ticket).filter(Ticket.status == "clarifying").all()
    changed = sum(resolve_clarification_timeout(db, ticket, timestamp, commit=False) for ticket in tickets)
    if changed:
        db.commit()
    return changed


def _owned_ticket(db: Session, ticket_id: int, user: User) -> Ticket:
    """Return a ticket only when it belongs to the authenticated employee."""

    ticket = db.get(Ticket, ticket_id)
    if ticket is None or ticket.employee_user_id != user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Ticket not found")
    expired = resolve_clarification_timeout(db, ticket)
    if expired:
        ticket.status_update_message = "The clarification window expired; your best suggested team is handling the request."
    return ticket


@router.post("/intake/start", response_model=IntakeStartResponse, status_code=status.HTTP_201_CREATED)
def start_intake(
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("employee")),
) -> IntakeStartResponse:
    """Record when an employee opens an intake form."""

    if not user.employee_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Employee ID is required for pilot assignment")
    event = IntakeEvent(
        employee_id=user.employee_id,
        arm=stable_arm(user.employee_id),
        started_at=datetime.now(timezone.utc),
    )
    db.add(event)
    db.commit()
    db.refresh(event)
    return IntakeStartResponse(event_id=event.id, experiment_arm=event.arm)


@router.post("/tickets/{ticket_id}/clarify", response_model=EmployeeFeedbackResponse)
def clarify_ticket(
    ticket_id: int,
    payload: ClarifyRequest,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("employee")),
) -> EmployeeFeedbackResponse:
    """Answer the one team-specific medium-confidence clarification question."""

    ticket = _owned_ticket(db, ticket_id, user)
    if ticket.status != "clarifying":
        if ticket.status_update_message and "clarification window expired" in ticket.status_update_message:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="The clarification window expired; the best suggested team was retained")
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Ticket is not awaiting clarification")
    now = datetime.now(timezone.utc)
    text = build_routing_text(
        ticket.category,
        ticket.title,
        ticket.need_answer,
        ticket.affected_answer,
        ticket.blocked_answer,
        f"{ticket.description} {payload.answer}",
    )
    prediction = predict_team(text)
    destination = prediction[0] if prediction else ticket.resolving_team
    if destination:
        ticket.resolving_team = destination
        ticket.first_resolver_team = ticket.first_resolver_team or destination
    ticket.status = "assigned"
    ticket.clarifying_answer = payload.answer
    ticket.clarifying_answered_at = now
    ticket.status_update_message = "Your clarification was received and the ticket was routed."
    if prediction:
        ticket.confidence = prediction[1]
        ticket.confidence_band = "high" if prediction[1] >= 0.9 else "medium"
    ticket.updated_at = now
    record_assignment(db, ticket, destination, "model_medium_clarified", user.id, now)
    db.add(
        AuditLog(
            actor_user_id=user.id,
            event_type="medium_ticket_clarified",
            entity_type="ticket",
            entity_id=str(ticket.id),
            details_json=f'{{"answer":"{payload.answer[:500].replace(chr(34), chr(39))}"}}',
        )
    )
    db.commit()
    return EmployeeFeedbackResponse(
        ticket_id=ticket.id,
        status=ticket.status,
        status_message="Your clarification was received and the ticket was routed.",
        csat_score=ticket.csat_score,
        csat_at=ticket.csat_at,
        reopened_at=ticket.reopened_at,
    )


@router.post("/tickets/{ticket_id}/csat", response_model=EmployeeFeedbackResponse)
def submit_csat(
    ticket_id: int,
    payload: CSATRequest,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("employee")),
) -> EmployeeFeedbackResponse:
    """Record a one-time 1-5 satisfaction score after closure."""

    ticket = _owned_ticket(db, ticket_id, user)
    if ticket.status != "closed":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="CSAT is available after ticket closure")
    if ticket.csat_score is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Feedback has already been submitted")
    now = datetime.now(timezone.utc)
    ticket.csat_score = payload.score
    ticket.csat_at = now
    db.add(
        AuditLog(
            actor_user_id=user.id,
            event_type="employee_csat_submitted",
            entity_type="ticket",
            entity_id=str(ticket.id),
            details_json=f'{{"score":{payload.score}}}',
        )
    )
    db.commit()
    return EmployeeFeedbackResponse(
        ticket_id=ticket.id,
        status=ticket.status,
        status_message="Your request has been marked as resolved.",
        csat_score=ticket.csat_score,
        csat_at=ticket.csat_at,
        reopened_at=ticket.reopened_at,
    )


@router.post("/tickets/{ticket_id}/still-stuck", response_model=EmployeeFeedbackResponse)
def still_stuck(
    ticket_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("employee")),
) -> EmployeeFeedbackResponse:
    """Flag an open ticket once in every 24-hour window."""

    ticket = _owned_ticket(db, ticket_id, user)
    if ticket.status not in {"new", "triage", "assigned", "in_progress", "clarifying"}:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Only an open ticket can be flagged")
    now = datetime.now(timezone.utc)
    recent = (
        db.query(AuditLog)
        .filter(
            AuditLog.event_type == "employee_still_stuck",
            AuditLog.entity_type == "ticket",
            AuditLog.entity_id == str(ticket.id),
        )
        .order_by(AuditLog.created_at.desc())
        .first()
    )
    if recent:
        recent_at = recent.created_at
        if recent_at.tzinfo is None:
            recent_at = recent_at.replace(tzinfo=timezone.utc)
        if now - recent_at < timedelta(hours=24):
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Still stuck was reported less than 24 hours ago")
    ticket.last_activity_at = now
    db.add(
        AuditLog(
            actor_user_id=user.id,
            event_type="employee_still_stuck",
            entity_type="ticket",
            entity_id=str(ticket.id),
            details_json='{"level":"lead_alert"}',
        )
    )
    db.commit()
    return EmployeeFeedbackResponse(
        ticket_id=ticket.id,
        status=ticket.status,
        status_message="The support team was notified that you are still waiting.",
    )


@router.post("/tickets/{ticket_id}/reopen", response_model=EmployeeFeedbackResponse)
def reopen_ticket(
    ticket_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("employee")),
) -> EmployeeFeedbackResponse:
    """Reopen an employee's closed ticket and return it to its resolver team."""

    ticket = _owned_ticket(db, ticket_id, user)
    if ticket.status != "closed" or not ticket.resolving_team:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Only a closed ticket can be reopened")
    now = datetime.now(timezone.utc)
    ticket.status = "assigned"
    ticket.closed_at = None
    ticket.fixed_by_team = None
    ticket.closing_team = None
    ticket.resolution_code = None
    ticket.reopened_at = now
    ticket.updated_at = now
    record_assignment(db, ticket, ticket.resolving_team, "employee_reopen", user.id, now)
    db.add(
        AuditLog(
            actor_user_id=user.id,
            event_type="employee_ticket_reopened",
            entity_type="ticket",
            entity_id=str(ticket.id),
            details_json=f'{{"team":"{ticket.resolving_team}"}}',
        )
    )
    db.commit()
    return EmployeeFeedbackResponse(
        ticket_id=ticket.id,
        status=ticket.status,
        status_message="Your request has been reopened and returned to the support team.",
        csat_score=ticket.csat_score,
        csat_at=ticket.csat_at,
        reopened_at=ticket.reopened_at,
    )
