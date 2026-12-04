"""Admin-only configuration and audit endpoints."""

import json
from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import require_roles
from app.models import AuditLog, RoutingSettings, User
from app.routing import get_confidence_thresholds, get_shadow_mode
from app.schemas import AuditEventResponse, RoutingThresholdResponse, RoutingThresholdUpdate

router = APIRouter(prefix="/admin", tags=["administration"])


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
    return RoutingThresholdResponse(high_threshold=high, medium_threshold=medium, shadow_mode=get_shadow_mode(db))


@router.put("/thresholds", response_model=RoutingThresholdResponse)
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
    settings.high_threshold = payload.high_threshold
    settings.medium_threshold = payload.medium_threshold
    if payload.shadow_mode is not None:
        settings.shadow_mode = payload.shadow_mode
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
    return RoutingThresholdResponse(
        high_threshold=settings.high_threshold,
        medium_threshold=settings.medium_threshold,
        shadow_mode=settings.shadow_mode,
    )