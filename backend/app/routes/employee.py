"""Employee-owned intake, feedback, and reopen operations."""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import require_roles
from app.experiment import stable_arm
from app.models import AuditLog, IntakeEvent, Ticket, User
from app.schemas import CSATRequest, EmployeeFeedbackResponse, IntakeStartResponse
from app.services.assignment import record_assignment

router = APIRouter(tags=["employee ticket workflows"])


def _owned_ticket(db: Session, ticket_id: int, user: User) -> Ticket:
    """Return a ticket only when it belongs to the authenticated employee."""

    ticket = db.get(Ticket, ticket_id)
    if ticket is None or ticket.employee_user_id != user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Ticket not found")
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
