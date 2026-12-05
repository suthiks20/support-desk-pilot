"""FastAPI application entry point."""

from contextlib import asynccontextmanager
import json
from datetime import datetime, timezone

from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import Base, SessionLocal, engine, get_db, upgrade_sqlite_schema
from app.dependencies import get_current_user, require_roles
from app.experiment import stable_arm
from app.models import ApprovalRequest, RoutingDecision, RoutingSettings, Ticket, User
from app.ml.text import build_routing_text
from app.routing import get_confidence_thresholds, get_shadow_mode, route_ticket
from app.routes import admin as admin_routes
from app.routes import analytics as analytics_routes
from app.routes import approvals as approval_routes
from app.routes import calculator as calculator_routes
from app.routes import employee as employee_routes
from app.routes import resolver as resolver_routes
from app.routes import staff as staff_routes
from app.schemas import CreateTicketRequest, LoginRequest, TicketResponse, TokenResponse, UserResponse
from app.security import create_access_token, verify_password
from app.services.assignment import record_assignment
from app.services.approvals import create_approval_request
from app.services.intake import submit_intake_event
from app.services.triage import triage_capacity_state

STATUS_MESSAGES = {
    "triage": "Your request is waiting for a support specialist to review it.",
    "assigned": "Your request has been sent to the support team shown below.",
    "in_progress": "A support specialist is working on your request.",
    "closed": "Your request has been marked as resolved.",
}


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Create schema, optionally seed a demo, and ensure the classifier is available."""

    Base.metadata.create_all(bind=engine)
    upgrade_sqlite_schema(engine)
    settings = get_settings()
    if settings.auto_seed:
        if settings.demo_password is None:
            raise RuntimeError("SUPPORT_DESK_DEMO_PASSWORD is required when SUPPORT_DESK_AUTO_SEED=true")
        from app.seed.baseline import seed_if_empty

        with SessionLocal() as db:
            seed_if_empty(db, settings.demo_password.get_secret_value())

    from app.classifier import MODEL_VERSION, load_classifier, train_classifier, train_synthetic_classifier

    artifact = load_classifier()
    if artifact is None or artifact.get("version") != MODEL_VERSION:
        with SessionLocal() as db:
            trained_count = train_classifier(db)
        if not trained_count:
            train_synthetic_classifier()
    yield


app = FastAPI(title="Support Desk Pilot", version="0.1.0", lifespan=lifespan)
cors_origins = [origin.strip() for origin in get_settings().cors_origins.split(",") if origin.strip()]
if cors_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )
app.include_router(staff_routes.router)
app.include_router(resolver_routes.router)
app.include_router(approval_routes.router)
app.include_router(calculator_routes.router)
app.include_router(employee_routes.router)
app.include_router(admin_routes.router)
app.include_router(analytics_routes.router)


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


@app.get("/health")
def health_check(db: Session = Depends(get_db)) -> dict[str, str | bool]:
    """Expose liveness, synthetic-data status, and whether baseline rows exist."""

    seeded = db.query(Ticket).filter(
        Ticket.synthetic.is_(True),
        Ticket.scenario == "baseline",
    ).first() is not None
    return {"status": "ok", "data": "synthetic", "seeded": seeded}


@app.post("/auth/login", response_model=TokenResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> TokenResponse:
    """Authenticate a user and return a signed bearer token."""

    user = db.query(User).filter(User.username == payload.username).first()
    if user is None or not user.active or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid username or password")
    return TokenResponse(access_token=create_access_token(user.id), user=serialize_user(user))


@app.get("/auth/me", response_model=UserResponse)
def current_user(user: User = Depends(get_current_user)) -> UserResponse:
    """Return the authenticated user's safe profile."""

    return serialize_user(user)


@app.get("/admin/ping", dependencies=[Depends(require_roles("admin"))])
def admin_ping() -> dict[str, str]:
    """Provide a small protected route that demonstrates role enforcement."""

    return {"status": "admin access granted"}


@app.post("/tickets", response_model=TicketResponse, status_code=status.HTTP_201_CREATED)
def create_ticket(
    payload: CreateTicketRequest,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("employee")),
) -> TicketResponse:
    """Create and route a ticket while preserving employee-level arm assignment."""

    if not user.employee_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Employee ID is required for pilot assignment")
    arm = stable_arm(user.employee_id)
    if arm == "treatment" and not all(
        (payload.need_answer, payload.affected_answer, payload.blocked_answer, payload.access_request_confirmed)
    ):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Treatment intake requires all four questions")
    if payload.parent_ticket_id is not None:
        parent = db.get(Ticket, payload.parent_ticket_id)
        if parent is None or parent.employee_user_id != user.id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Follow-up ticket not found")

    now = datetime.now(timezone.utc)
    ticket = Ticket(
        employee_user_id=user.id,
        category=payload.category,
        title=payload.title,
        description=payload.description,
        need_answer=payload.need_answer if arm == "treatment" else None,
        affected_answer=payload.affected_answer if arm == "treatment" else None,
        blocked_answer=payload.blocked_answer if arm == "treatment" else None,
        access_request_confirmed=(
            True if payload.access_request_confirmed == "yes"
            else False if payload.access_request_confirmed == "no"
            else None
        ) if arm == "treatment" else None,
        experiment_arm=arm,
        status="new",
        synthetic=True,
        created_at=now,
        updated_at=now,
        parent_ticket_id=payload.parent_ticket_id,
        is_urgent=payload.is_urgent,
        device_info=(json.dumps({"device_type": payload.device_type, "os": payload.os_name}) if arm == "treatment" and (payload.device_type or payload.os_name) else None),
        vpn_details=(json.dumps({"client_version": payload.vpn_client_version, "error_text": payload.vpn_error_text}) if arm == "treatment" and (payload.vpn_client_version or payload.vpn_error_text) else None),
        last_activity_at=now,
    )
    db.add(ticket)
    db.flush()
    submit_intake_event(db, user, arm, payload.intake_event_id, ticket.id, now)

    routing_text = build_routing_text(
        payload.category,
        payload.title,
        payload.need_answer if arm == "treatment" else None,
        payload.affected_answer if arm == "treatment" else None,
        payload.blocked_answer if arm == "treatment" else None,
        payload.description,
    )
    if arm == "treatment":
        if payload.device_type or payload.os_name:
            routing_text += f". Device type: {payload.device_type or 'not stated'}. OS: {payload.os_name or 'not stated'}"
        if payload.vpn_client_version or payload.vpn_error_text:
            routing_text += f". VPN client: {payload.vpn_client_version or 'not stated'}. VPN error: {payload.vpn_error_text or 'not stated'}"
    high_threshold, medium_threshold = get_confidence_thresholds(db)
    settings = get_settings()
    route = route_ticket(
        payload.category,
        routing_text,
        arm,
        high_threshold,
        medium_threshold,
        settings.legacy_other_team,
        get_shadow_mode(db),
    )
    if arm == "treatment" and payload.access_request_confirmed == "no":
        from app.routing import ACCESS_GRANT_TERMS
        if ACCESS_GRANT_TERMS.search(routing_text):
            route = type(route)(
                "Human Triage", "Human Triage", route.confidence, "low", "unmarked_grant_triage", route.model_version
            )
    capacity = triage_capacity_state(db, now)
    if arm == "treatment" and route.confidence_band == "low" and route.decision_type != "unmarked_grant_triage":
        if capacity["used_minutes"] >= capacity["capacity_minutes"]:
            route = type(route)(
                route.suggested_team,
                route.suggested_team,
                route.confidence,
                "low",
                "triage_overflow",
                route.model_version,
                route.suggestions,
            )
    is_triage = route.confidence_band == "low" and route.decision_type != "triage_overflow"
    is_medium = route.confidence_band == "medium"
    ticket.resolving_team = None if is_triage else route.assigned_team
    ticket.first_resolver_team = None if is_triage else route.assigned_team
    ticket.confidence = route.confidence
    ticket.confidence_band = route.confidence_band
    ticket.status = "triage" if is_triage else "clarifying" if is_medium else "assigned"
    if is_medium:
        ticket.clarifying_asked_at = now
    ticket.updated_at = datetime.now(timezone.utc)
    if is_triage:
        record_assignment(db, ticket, None, "triage_human", None, now)
    else:
        assignment_kind = {
            "legacy": "legacy",
            "obvious_rule": "rule",
            "auto_route": "model_high",
            "flagged_route": "model_medium",
        }.get(route.decision_type, "rule")
        record_assignment(db, ticket, route.assigned_team, assignment_kind, None, now)
    db.add(
        RoutingDecision(
            ticket_id=ticket.id,
            inputs_json=json.dumps({"category": payload.category, "text": routing_text}),
            model_version=route.model_version,
            suggested_team=route.suggested_team,
            confidence=route.confidence,
            confidence_band=route.confidence_band,
            decision_type=route.decision_type,
            suggestions_json=json.dumps(
                [{"team": team, "confidence": confidence} for team, confidence in route.suggestions[:3]]
            ) if route.suggestions else None,
        )
    )
    settings_row = db.get(RoutingSettings, 1)
    if arm == "treatment" and (settings_row is None or settings_row.approval_at_creation_enabled):
        create_approval_request(db, ticket, requested_at=now)
    db.commit()
    db.refresh(ticket)
    return serialize_ticket(ticket)


@app.get("/tickets", response_model=list[TicketResponse])
def list_my_tickets(
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("employee")),
) -> list[TicketResponse]:
    """List only tickets belonging to the authenticated employee."""

    tickets = (
        db.query(Ticket)
        .filter(Ticket.employee_user_id == user.id)
        .order_by(Ticket.created_at.desc(), Ticket.id.desc())
        .limit(100)
        .all()
    )
    return [serialize_ticket(ticket) for ticket in tickets]


@app.get("/tickets/{ticket_id}", response_model=TicketResponse)
def get_my_ticket(
    ticket_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("employee")),
) -> TicketResponse:
    """Return status only when the ticket belongs to the authenticated employee."""

    ticket = db.get(Ticket, ticket_id)
    if ticket is None or ticket.employee_user_id != user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Ticket not found")
    return serialize_ticket(ticket)