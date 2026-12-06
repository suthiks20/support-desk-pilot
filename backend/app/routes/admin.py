"""Admin-only configuration and audit endpoints."""

import json
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import require_roles
from app.models import ApprovalRequest, AuditLog, RoutingSettings, User
from app.routing import get_break_even, get_confidence_thresholds, get_shadow_mode
from app.classifier import load_classifier
from app.services.gate import evaluate_closed_ticket_gate
from app.schemas import (
    ApprovalSettingsResponse,
    ApprovalSettingsUpdate,
    AuditEventResponse,
    RoutingThresholdResponse,
    RoutingThresholdUpdate,
    RoutingWorkflowSettings,
    StuckThresholdResponse,
    StuckThresholdUpdate,
)
from app.services.stuck import get_stuck_thresholds, historical_thresholds

router = APIRouter(prefix="/admin", tags=["administration"])


@router.get("/routing-workflow-settings", response_model=RoutingWorkflowSettings)
def read_routing_workflow_settings(
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin")),
) -> RoutingWorkflowSettings:
    """Read clarification timeout and weekly liaison capacity settings."""

    settings = db.get(RoutingSettings, 1)
    return RoutingWorkflowSettings(
        clarification_timeout_minutes=settings.clarification_timeout_minutes if settings else 120,
        triage_weekly_capacity_minutes=settings.triage_weekly_capacity_minutes if settings else 1200,
    )


@router.put("/routing-workflow-settings", response_model=RoutingWorkflowSettings)
def update_routing_workflow_settings(
    payload: RoutingWorkflowSettings,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("admin")),
) -> RoutingWorkflowSettings:
    """Persist timeout and triage capacity controls and audit the change."""

    settings = db.get(RoutingSettings, 1)
    if settings is None:
        settings = RoutingSettings(id=1)
        db.add(settings)
        db.flush()
    settings.clarification_timeout_minutes = payload.clarification_timeout_minutes
    settings.triage_weekly_capacity_minutes = payload.triage_weekly_capacity_minutes
    settings.updated_by_user_id = user.id
    settings.updated_at = datetime.now(timezone.utc)
    db.add(AuditLog(
        actor_user_id=user.id,
        event_type="routing_workflow_settings_changed",
        entity_type="routing_settings",
        entity_id="1",
        details_json=json.dumps(payload.model_dump()),
    ))
    db.commit()
    return payload


@router.get("/approval-settings", response_model=ApprovalSettingsResponse)
def read_approval_settings(
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin")),
) -> ApprovalSettingsResponse:
    """Show whether privileged treatment approvals are created at intake."""

    settings = db.get(RoutingSettings, 1)
    waits = [
        (approval.decided_at - approval.requested_at).total_seconds() / 3600
        for approval in db.query(ApprovalRequest).all()
        if approval.decided_at and approval.requested_at
    ]
    return ApprovalSettingsResponse(
        approval_at_creation_enabled=settings.approval_at_creation_enabled if settings else True,
        measured_wait_hours=round(sum(waits) / len(waits), 2) if waits else None,
        approval_swap_threshold_hours=settings.approval_swap_threshold_hours if settings else 3.5,
    )


@router.put("/approval-settings", response_model=ApprovalSettingsResponse)
def update_approval_settings(
    payload: ApprovalSettingsUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("admin")),
) -> ApprovalSettingsResponse:
    """Persist approval timing policy and audit the change."""

    settings = db.get(RoutingSettings, 1)
    if settings is None:
        settings = RoutingSettings(id=1)
        db.add(settings)
        db.flush()
    settings.approval_at_creation_enabled = payload.approval_at_creation_enabled
    settings.approval_swap_threshold_hours = payload.approval_swap_threshold_hours
    settings.updated_by_user_id = user.id
    settings.updated_at = datetime.now(timezone.utc)
    db.add(AuditLog(
        actor_user_id=user.id,
        event_type="approval_settings_changed",
        entity_type="routing_settings",
        entity_id="1",
        details_json=json.dumps(payload.model_dump()),
    ))
    db.commit()
    return read_approval_settings(db, user)


@router.get("/audit", response_model=list[AuditEventResponse])
def read_audit_log(
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin")),
) -> list[AuditEventResponse]:
    """List the latest routing, approval, and configuration events for admins."""

    events = db.query(AuditLog).order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).limit(100).all()
    actors = {
        user.id: user.username
        for user in db.query(User).filter(User.id.in_([event.actor_user_id for event in events if event.actor_user_id])).all()
    }
    return [
        AuditEventResponse(
            id=event.id,
            actor_username=actors.get(event.actor_user_id),
            event_type=event.event_type,
            entity_type=event.entity_type,
            entity_id=event.entity_id,
            details_json=event.details_json,
            created_at=event.created_at,
        )
        for event in events
    ]


@router.get("/thresholds", response_model=RoutingThresholdResponse)
def read_thresholds(
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin")),
) -> RoutingThresholdResponse:
    """Read the confidence gates used on newly created treatment tickets."""

    high, medium = get_confidence_thresholds(db)
    settings = db.get(RoutingSettings, 1)
    p_h = settings.p_h if settings else 0.80
    t_hours = settings.t_hours if settings else 1.0
    d_hours = settings.d_hours if settings else 10.0
    return RoutingThresholdResponse(
        high_threshold=high,
        medium_threshold=medium,
        shadow_mode=get_shadow_mode(db),
        p_h=p_h,
        t_hours=t_hours,
        d_hours=d_hours,
        break_even=p_h - t_hours / d_hours,
        gate_passed=bool(evaluate_closed_ticket_gate(db, high)["passed"]),
    )


@router.put("/thresholds", response_model=RoutingThresholdResponse, response_model_exclude_unset=True)
def update_thresholds(
    payload: RoutingThresholdUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("admin")),
) -> RoutingThresholdResponse:
    """Persist validated gates and append an audit record of the configuration change."""

    settings = db.get(RoutingSettings, 1)
    if settings is None:
        settings = RoutingSettings(id=1)
        db.add(settings)
        db.flush()
    settings.high_threshold = payload.high_threshold
    settings.medium_threshold = payload.medium_threshold
    if payload.shadow_mode is False:
        gate = evaluate_closed_ticket_gate(db, payload.high_threshold)
        if not gate["passed"] and not payload.override_reason:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Week-6 gate has not passed; provide a written override reason",
            )
        if not gate["passed"]:
            db.add(
                AuditLog(
                    actor_user_id=user.id,
                    event_type="shadow_mode_override",
                    entity_type="routing_settings",
                    entity_id="1",
                    details_json=json.dumps({"reason": payload.override_reason, "gate": gate}),
                )
            )
    if payload.shadow_mode is not None:
        settings.shadow_mode = payload.shadow_mode
    if payload.p_h is not None:
        settings.p_h = payload.p_h
    if payload.t_hours is not None:
        settings.t_hours = payload.t_hours
    if payload.d_hours is not None:
        settings.d_hours = payload.d_hours
    settings.updated_by_user_id = user.id
    settings.updated_at = datetime.now(timezone.utc)
    db.add(
        AuditLog(
            actor_user_id=user.id,
            event_type="routing_thresholds_changed",
            entity_type="routing_settings",
            entity_id="1",
            details_json=json.dumps(payload.model_dump()),
        )
    )
    db.commit()
    response_data: dict[str, object] = {
        "high_threshold": settings.high_threshold,
        "medium_threshold": settings.medium_threshold,
        "shadow_mode": settings.shadow_mode,
    }
    if any(value is not None for value in (payload.p_h, payload.t_hours, payload.d_hours)):
        response_data.update(
            p_h=settings.p_h,
            t_hours=settings.t_hours,
            d_hours=settings.d_hours,
            break_even=settings.p_h - settings.t_hours / settings.d_hours,
            gate_passed=bool(evaluate_closed_ticket_gate(db, settings.high_threshold)["passed"]),
        )
    return RoutingThresholdResponse(**response_data)


@router.get("/stuck-thresholds", response_model=StuckThresholdResponse)
def read_stuck_thresholds(
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin")),
) -> StuckThresholdResponse:
    """Return historical stuck-ticket thresholds and configured overrides."""

    return get_stuck_thresholds(db)


@router.put("/stuck-thresholds", response_model=StuckThresholdResponse)
def update_stuck_thresholds(
    payload: StuckThresholdUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("admin")),
) -> StuckThresholdResponse:
    """Save valid overrides and audit the configuration change."""

    historical_p75, historical_p90 = historical_thresholds(db)
    effective_p75 = payload.p75_override_hours if payload.p75_override_hours is not None else historical_p75
    effective_p90 = payload.p90_override_hours if payload.p90_override_hours is not None else historical_p90
    if effective_p75 >= effective_p90:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="P90 threshold must be greater than P75 threshold",
        )
    settings = db.get(RoutingSettings, 1)
    if settings is None:
        settings = RoutingSettings(id=1)
        db.add(settings)
    settings.stuck_p75_override_hours = payload.p75_override_hours
    settings.stuck_p90_override_hours = payload.p90_override_hours
    settings.updated_by_user_id = user.id
    settings.updated_at = datetime.now(timezone.utc)
    db.add(
        AuditLog(
            actor_user_id=user.id,
            event_type="stuck_thresholds_changed",
            entity_type="routing_settings",
            entity_id="1",
            details_json=json.dumps(payload.model_dump()),
        )
    )
    db.commit()
    return get_stuck_thresholds(db)