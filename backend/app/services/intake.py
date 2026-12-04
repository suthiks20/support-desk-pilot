"""Intake-event association helpers for employee ticket creation."""

from datetime import datetime

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.models import IntakeEvent, User


def submit_intake_event(
    db: Session,
    employee: User,
    arm: str,
    event_id: int | None,
    ticket_id: int,
    submitted_at: datetime,
) -> IntakeEvent:
    """Attach the ticket submission to its valid intake event."""

    if not employee.employee_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Employee ID is required for intake timing")
    if event_id is None:
        event = IntakeEvent(
            employee_id=employee.employee_id,
            arm=arm,
            started_at=submitted_at,
        )
        db.add(event)
        db.flush()
    else:
        event = db.get(IntakeEvent, event_id)
        if (
            event is None
            or event.employee_id != employee.employee_id
            or event.arm != arm
            or event.submitted_at is not None
        ):
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Intake session is invalid or already submitted")
    event.submitted_at = submitted_at
    event.ticket_id = ticket_id
    return event
