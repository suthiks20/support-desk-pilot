"""Safe serialization helpers for employee-facing records."""

from app.experiment import stable_arm
from app.models import Ticket, User
from app.schemas import TicketResponse, UserResponse

STATUS_MESSAGES = {
    "triage": "Your request is waiting for a support specialist to review it.",
    "assigned": "Your request has been sent to the support team shown below.",
    "clarifying": "Your support team needs one clarification before proceeding.",
    "in_progress": "A support specialist is working on your request.",
    "closed": "Your request has been marked as resolved.",
}


def serialize_user(user: User) -> UserResponse:
    """Build a safe user response including the stable employee assignment."""

    arm = stable_arm(user.employee_id) if user.role == "employee" and user.employee_id else None
    return UserResponse.model_validate(user).model_copy(update={"experiment_arm": arm})


def serialize_ticket(ticket: Ticket) -> TicketResponse:
    """Map persisted state to the employee-facing ticket response."""

    approval_status = ticket.approval_requests[0].status if ticket.approval_requests else None
    status_message = (
        "Your request is waiting for a human approval decision."
        if approval_status == "pending"
        else STATUS_MESSAGES.get(ticket.status, "Your request has been received.")
    )
    return TicketResponse(
        id=ticket.id,
        category=ticket.category,
        title=ticket.title,
        description=ticket.description,
        status=ticket.status,
        status_message=status_message,
        experiment_arm=ticket.experiment_arm,
        assigned_team=ticket.resolving_team,
        first_resolver_team=ticket.first_resolver_team,
        fixed_by_team=ticket.fixed_by_team,
        confidence=ticket.confidence,
        confidence_band=ticket.confidence_band,
        approval_status=approval_status,
        parent_ticket_id=ticket.parent_ticket_id,
        csat_score=ticket.csat_score,
        csat_at=ticket.csat_at,
        reopened_at=ticket.reopened_at,
        is_urgent=ticket.is_urgent,
        status_update_message=ticket.status_update_message,
        clarification_question=(
            f"What is the most important detail for {ticket.resolving_team} to know?"
            if ticket.status == "clarifying" else None
        ),
        clarifying_asked_at=ticket.clarifying_asked_at,
        clarifying_answered_at=ticket.clarifying_answered_at,
        created_at=ticket.created_at,
        updated_at=ticket.updated_at,
    )
