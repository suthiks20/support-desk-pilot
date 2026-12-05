"""Human-only approval decision lane; no provisioning operation exists here."""

import json
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import case
from sqlalchemy.orm import Session, joinedload

from app.database import get_db
from app.dependencies import require_roles
from app.models import ApprovalRequest, AuditLog, Ticket, User
from app.schemas import ApprovalDecisionRequest, ApprovalResponse

router = APIRouter(prefix="/approvals", tags=["human approvals"])


def _response(request: ApprovalRequest) -> ApprovalResponse:
    """Serialize an approval together with its synthetic employee and ticket labels."""

    return ApprovalResponse(
        id=request.id,
        ticket_id=request.ticket_id,
        employee_name=request.ticket.employee.display_name,
        ticket_title=request.ticket.title,
        action_type=request.action_type,
        status=request.status,
        requested_at=request.requested_at,
        decided_at=request.decided_at,
        decision_note=request.decision_note,
        context_summary=request.context_summary,
        authority=request.authority,
    )


@router.get("", response_model=list[ApprovalResponse])
def approval_queue(
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("approver", "admin")),
) -> list[ApprovalResponse]:
    """List human approval requests, with pending decisions first."""

    requests = (
        db.query(ApprovalRequest)
        .options(joinedload(ApprovalRequest.ticket).joinedload(Ticket.employee))
        .order_by(case((ApprovalRequest.status == "pending", 0), else_=1), ApprovalRequest.requested_at.asc())
        .limit(200)
        .all()
    )
    return [_response(request) for request in requests]


@router.post("/{approval_id}/decision", response_model=ApprovalResponse)
def decide_approval(
    approval_id: int,
    payload: ApprovalDecisionRequest,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("approver", "admin")),
) -> ApprovalResponse:
    """Record only a human approval/rejection; this endpoint never grants access."""

    request = (
        db.query(ApprovalRequest)
        .options(joinedload(ApprovalRequest.ticket).joinedload(Ticket.employee))
        .filter(ApprovalRequest.id == approval_id)
        .first()
    )
    if request is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Approval request not found")
    if request.status != "pending":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Approval has already been decided")
    if not request.context_summary:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Approval context is required")
    required_authority_users = {
        "network_owner": "demo_approver_network",
        "security_owner": "demo_approver_security",
    }
    legacy_authorized = user.username.startswith("human_approver") or user.username == "demo_approver"
    if user.role != "admin" and not legacy_authorized and user.username != required_authority_users.get(request.authority or ""):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Approver is not authorized for this action")
    request.status = "approved" if payload.decision == "approve" else "rejected"
    request.decided_at = datetime.now(timezone.utc)
    request.decided_by_user_id = user.id
    request.decision_note = payload.note
    request.ticket.approval_decided_at = request.decided_at
    db.add(
        AuditLog(
            actor_user_id=user.id,
            event_type="approval_decision",
            entity_type="approval_request",
            entity_id=str(request.id),
            details_json=json.dumps({"decision": request.status, "ticket_id": request.ticket_id, "note": payload.note}),
        )
    )
    db.commit()
    db.refresh(request)
    return _response(request)