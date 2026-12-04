"""FastAPI application entry point."""

from contextlib import asynccontextmanager
import json
from datetime import datetime, timezone

from fastapi import Depends, FastAPI, HTTPException, status
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import Base, SessionLocal, engine, get_db
from app.dependencies import get_current_user, require_roles
from app.experiment import stable_arm
from app.classifier import mask_sensitive_text
from app.models import ApprovalRequest, RoutingDecision, Ticket, User
from app.routing import classify_action_type, get_confidence_thresholds, route_ticket
from app.routes import admin as admin_routes
from app.routes import analytics as analytics_routes
from app.routes import approvals as approval_routes
from app.routes import resolver as resolver_routes
from app.routes import staff as staff_routes
from app.schemas import CreateTicketRequest, LoginRequest, TicketResponse, TokenResponse, UserResponse
from app.security import create_access_token, verify_password
from app.services.assignment import record_assignment

STATUS_MESSAGES = {
    "triage": "Your request is waiting for a support specialist to review it.",
    "assigned": "Your request has been sent to the support team shown below.",
    "in_progress": "A support specialist is working on your request.",
    "closed": "Your request has been marked as resolved.",
}


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Create the initial schema for the pilot's SQLite deployment."""

    Base.metadata.create_all(bind=engine)
    from app.classifier import MODEL_PATH, train_classifier

    if not MODEL_PATH.exists():
        with SessionLocal() as db:
            train_classifier(db)
    yield


app = FastAPI(title="Support Desk Pilot", version="0.1.0", lifespan=lifespan)
app.include_router(staff_routes.router)
app.include_router(resolver_routes.router)
app.include_router(approval_routes.router)
app.include_router(admin_routes.router)
app.include_router(analytics_routes.router)


def serialize_user(user: User) -> UserResponse:
    """Build a safe user response including the stable employee assignment."""

    arm = stable_arm(user.employee_id) if user.role == "employee" and user.employee_id else None
    return UserResponse.model_validate(user).model_copy(update={"experiment_arm": arm})


def serialize_ticket(ticket: Ticket) -> TicketResponse:
    """Map persisted state to the employee-facing ticket response."""

    return TicketResponse(
        id=ticket.id,
        category=ticket.category,
        title=ticket.title,
        description=ticket.description,
        status=ticket.status,
        status_message=STATUS_MESSAGES.get(ticket.status, "Your request has been received."),
        experiment_arm=ticket.experiment_arm,
        assigned_team=ticket.resolving_team,
        first_resolver_team=ticket.first_resolver_team,
        fixed_by_team=ticket.fixed_by_team,
        confidence=ticket.confidence,
        confidence_band=ticket.confidence_band,
        approval_status=ticket.approval_requests[0].status if ticket.approval_requests else None,
        created_at=ticket.created_at,
        updated_at=ticket.updated_at,
    )


@app.get("/health")
def health_check() -> dict[str, str]:
    """Expose a public liveness check."""

    return {"status": "ok", "data": "synthetic"}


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
    if arm == "treatment" and not all((payload.need_answer, payload.affected_answer, payload.blocked_answer)):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Treatment intake requires all three questions")

    now = datetime.now(timezone.utc)
    ticket = Ticket(
        employee_user_id=user.id,
        category=payload.category,
        title=payload.title,
        description=payload.description,
        need_answer=payload.need_answer if arm == "treatment" else None,
        affected_answer=payload.affected_answer if arm == "treatment" else None,
        blocked_answer=payload.blocked_answer if arm == "treatment" else None,
        experiment_arm=arm,
        status="new",
        synthetic=True,
        created_at=now,
        updated_at=now,
    )
    db.add(ticket)
    db.flush()

    raw_routing_text = " ".join(
        value
        for value in (
            payload.category,
            payload.title,
            payload.need_answer if arm == "treatment" else None,
            payload.affected_answer if arm == "treatment" else None,
            payload.blocked_answer if arm == "treatment" else None,
            payload.description,
        )
        if value
    )
    routing_text = mask_sensitive_text(raw_routing_text)
    high_threshold, medium_threshold = get_confidence_thresholds(db)
    settings = get_settings()
    route = route_ticket(
        payload.category,
        routing_text,
        arm,
        high_threshold,
        medium_threshold,
        settings.legacy_other_team,
    )
    is_triage = route.confidence_band == "low"
    ticket.resolving_team = None if is_triage else route.assigned_team
    ticket.first_resolver_team = None if is_triage else route.assigned_team
    ticket.confidence = route.confidence
    ticket.confidence_band = route.confidence_band
    ticket.status = "triage" if is_triage else "assigned"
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
        )
    )
    action_text = mask_sensitive_text(
        " ".join(
            value
            for value in (
                payload.title,
                payload.description,
                payload.need_answer if arm == "treatment" else None,
                payload.affected_answer if arm == "treatment" else None,
            )
            if value
        )
    )
    action_type = classify_action_type(action_text)
    if action_type in {"access_grant", "admin_change", "unknown"}:
        db.add(ApprovalRequest(ticket_id=ticket.id, action_type=action_type, status="pending"))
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