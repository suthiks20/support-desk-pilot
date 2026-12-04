"""Arm-aware privileged action detection and human approval request creation."""

from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.models import ApprovalRequest, Ticket
from app.routing import classify_action_type


def ticket_action_type(ticket: Ticket) -> str | None:
    """Return the privileged action type or None for known standard support."""

    if ticket.experiment_arm == "treatment" and ticket.access_request_confirmed is not False:
        return "access_grant"
    text = " ".join(
        value
        for value in (
            ticket.title,
            ticket.description,
            ticket.need_answer,
            ticket.affected_answer,
        )
        if value
    )
    action_type = classify_action_type(text)
    return None if action_type == "standard_support" else action_type


def create_approval_request(
    db: Session,
    ticket: Ticket,
    requested_at: datetime | None = None,
) -> ApprovalRequest | None:
    """Create a pending human approval when the request is privileged or unknown."""

    action_type = ticket_action_type(ticket)
    if action_type is None:
        return None
    timestamp = requested_at or datetime.now(timezone.utc)
    request = ApprovalRequest(
        ticket_id=ticket.id,
        action_type=action_type,
        status="pending",
        requested_at=timestamp,
    )
    ticket.approval_requested_at = timestamp
    db.add(request)
    return request