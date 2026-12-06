"""Validated API request and response shapes."""

from datetime import datetime
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator


class LoginRequest(BaseModel):
    """Credentials submitted to the login endpoint."""

    username: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=1, max_length=256)


class UserResponse(BaseModel):
    """Safe user details returned to the frontend."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    display_name: str
    role: str
    team: str | None
    experiment_arm: str | None = None


class TokenResponse(BaseModel):
    """JWT and the identity it represents."""

    access_token: str
    token_type: str = "bearer"
    user: UserResponse


class CreateTicketRequest(BaseModel):
    """Validated employee ticket intake; experiment arm is always server-assigned."""

    category: Literal["Other / unclear", "VPN access"]
    title: str = Field(min_length=3, max_length=180)
    description: str = Field(min_length=5, max_length=5000)
    need_answer: str | None = Field(default=None, max_length=1000)
    affected_answer: str | None = Field(default=None, max_length=1000)
    blocked_answer: Literal["yes", "partially", "no"] | None = None
    access_request_confirmed: Literal["yes", "no", "not_sure"] | None = None
    intake_event_id: int | None = Field(default=None, gt=0)
    parent_ticket_id: int | None = Field(default=None, gt=0)
    is_urgent: bool = False
    device_type: str | None = Field(default=None, max_length=80)
    os_name: str | None = Field(default=None, max_length=80)
    vpn_client_version: str | None = Field(default=None, max_length=80)
    vpn_error_text: str | None = Field(default=None, max_length=1000)


class TicketResponse(BaseModel):
    """Employee-visible ticket data and plain-language routing status."""

    id: int
    category: str
    title: str
    description: str
    status: str
    status_message: str
    experiment_arm: str
    assigned_team: str | None
    first_resolver_team: str | None
    fixed_by_team: str | None = None
    confidence: float | None
    confidence_band: str | None
    approval_status: str | None = None
    parent_ticket_id: int | None = None
    csat_score: int | None = None
    csat_at: datetime | None = None
    reopened_at: datetime | None = None
    is_urgent: bool = False
    status_update_message: str | None = None
    clarification_question: str | None = None
    clarifying_asked_at: datetime | None = None
    clarifying_answered_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class IntakeStartResponse(BaseModel):
    """New employee intake session for timing and abandonment measurement."""

    event_id: int
    experiment_arm: str


class EmployeeFeedbackResponse(BaseModel):
    """Result of employee feedback or a ticket reopen action."""

    ticket_id: int
    status: str
    status_message: str
    csat_score: int | None = None
    csat_at: datetime | None = None
    reopened_at: datetime | None = None


class ClarifyRequest(BaseModel):
    """One answer to the medium-confidence team-specific question."""

    answer: str = Field(min_length=3, max_length=1000)


class StatusUpdateRequest(BaseModel):
    """Resolver progress message that resets ticket idle activity."""

    message: str = Field(min_length=3, max_length=1000)


class CSATRequest(BaseModel):
    """Employee satisfaction score submitted after ticket resolution."""

    score: int = Field(ge=1, le=5)


class StaffTicketResponse(BaseModel):
    """Ticket details and queue timers visible to support staff."""

    id: int
    employee_name: str
    category: str
    title: str
    description: str
    status: str
    assigned_team: str | None
    first_resolver_team: str | None
    closing_team: str | None
    fixed_by_team: str | None
    resolution_code: str | None
    experiment_arm: str
    confidence: float | None
    confidence_band: str | None
    approval_status: str | None
    action_type: str | None
    created_at: datetime
    updated_at: datetime
    age_minutes: int
    first_touch_at: datetime | None = None
    first_touch_alert: bool = False
    stuck_level: str | None = None
    stuck_duration_hours: float | None = None
    stuck_p75_hours: float | None = None
    stuck_p90_hours: float | None = None
    suggestions: list[dict[str, float | str]] = []
    is_urgent: bool = False


class TriageRouteRequest(BaseModel):
    """Team selected by a human triage agent."""

    team: Literal[
        "Network Access",
        "Identity and Access",
        "Endpoint Support",
        "Software Packaging",
        "Security Operations",
        "HR Systems",
        "Finance Apps",
    ]


class ResolverRerouteRequest(TriageRouteRequest):
    """Destination team selected by a resolver for a flagged ticket."""

    note: str = Field(min_length=3, max_length=500)


class ResolverHandoffRequest(TriageRouteRequest):
    """Destination and reason for a resolver team hand-off."""

    reason: str = Field(min_length=3, max_length=500)


class ResolverConsultRequest(TriageRouteRequest):
    """Wrong-team consult logged without moving ticket ownership."""

    note: str = Field(min_length=3, max_length=500)


class ResolveTicketRequest(BaseModel):
    """Resolution code recorded by the closing resolver team."""

    resolution_code: Literal["fixed", "workaround", "not_reproducible", "duplicate", "other"]
    note: str = Field(min_length=3, max_length=1000)


class ApprovalResponse(BaseModel):
    """Human decision lane; approval does not provision access."""

    id: int
    ticket_id: int
    employee_name: str
    ticket_title: str
    action_type: str
    status: str
    requested_at: datetime
    decided_at: datetime | None
    decision_note: str | None
    context_summary: str | None = None
    authority: str | None = None


class ApprovalDecisionRequest(BaseModel):
    """Approver's explicit decision and required audit note."""

    decision: Literal["approve", "reject"]
    note: str = Field(min_length=3, max_length=1000)


class ApprovalAuditResult(BaseModel):
    """Analyst/admin result for a sampled privileged approval."""

    ok: bool
    note: str = Field(min_length=3, max_length=1000)


class RoutingThresholdResponse(BaseModel):
    """Current confidence gates used for future treatment tickets."""

    high_threshold: float
    medium_threshold: float
    shadow_mode: bool = True
    p_h: float | None = None
    t_hours: float | None = None
    d_hours: float | None = None
    break_even: float | None = None
    gate_passed: bool | None = None


class RoutingThresholdUpdate(BaseModel):
    """Validated admin change to the routing confidence gates."""

    high_threshold: float = Field(ge=0.75, le=1.0)
    medium_threshold: float = Field(ge=0.5, le=0.9)
    shadow_mode: bool | None = None
    p_h: float | None = Field(default=None, ge=0.5, le=1.0)
    t_hours: float | None = Field(default=None, gt=0, le=24)
    d_hours: float | None = Field(default=None, gt=0, le=100)
    override_reason: str | None = Field(default=None, min_length=10, max_length=500)

    @model_validator(mode="after")
    def validate_order(self) -> Self:
        """Reject thresholds unless the high gate is strictly above medium."""

        if self.high_threshold <= self.medium_threshold:
            raise ValueError("high_threshold must be greater than medium_threshold")
        return self


class StuckThresholdResponse(BaseModel):
    """Historical thresholds and optional admin overrides for stuck tickets."""

    p75_hours: float
    p90_hours: float
    p75_override_hours: float | None
    p90_override_hours: float | None


class StuckThresholdUpdate(BaseModel):
    """Optional positive overrides; null restores history-derived thresholds."""

    p75_override_hours: float | None = Field(default=None, gt=0, le=720)
    p90_override_hours: float | None = Field(default=None, gt=0, le=720)

    @model_validator(mode="after")
    def validate_order(self) -> Self:
        """Reject explicit overrides unless P90 is greater than P75."""

        if self.p75_override_hours is not None and self.p90_override_hours is not None:
            if self.p75_override_hours >= self.p90_override_hours:
                raise ValueError("P90 override must be greater than P75 override")
        return self


class ApprovalSettingsResponse(BaseModel):
    """Approval-at-creation setting and measured synthetic wait."""

    approval_at_creation_enabled: bool
    measured_wait_hours: float | None
    approval_swap_threshold_hours: float = 3.5


class ApprovalSettingsUpdate(BaseModel):
    """Admin-controlled approval timing policy."""

    approval_at_creation_enabled: bool
    approval_swap_threshold_hours: float = Field(default=3.5, ge=0, le=100)


class RoutingWorkflowSettings(BaseModel):
    """Admin-controlled clarification timeout and weekly triage budget."""

    clarification_timeout_minutes: int = Field(ge=1, le=1440)
    triage_weekly_capacity_minutes: int = Field(ge=2, le=100000)


class AuditEventResponse(BaseModel):
    """Admin-visible audit event with a safe actor identifier."""

    id: int
    actor_username: str | None
    event_type: str
    entity_type: str
    entity_id: str
    details_json: str
    created_at: datetime


class ArmMetrics(BaseModel):
    """Synthetic outcome metrics for one experiment arm."""

    tickets: int
    mean_resolution_hours: float | None
    median_resolution_hours: float | None
    p75_resolution_hours: float | None
    p90_resolution_hours: float | None
    misroute_rate: float | None
    ttfca_mean_hours: float | None
    ttfca_median_hours: float | None
    first_assignment_wait_mean_hours: float | None
    wrong_queue_time_mean_hours: float | None
    approval_wait_mean_hours: float | None
    idle_time_mean_hours: float | None
    active_work_mean_hours: float | None
    auto_routed_share: float
    override_rate: float
    triage_queue_size: int
    triage_queue_age_minutes: int
    csat_mean: float | None
    csat_response_rate: float
    reopen_rate: float
    repeat_contact_rate: float
    intake_mean_minutes: float | None
    intake_abandonment_rate: float


class AnalystSummary(BaseModel):
    """Synthetic-only high-level comparison for the analyst workspace."""

    synthetic: bool = True
    label: str = "Shadow-mode estimate on synthetic data"
    total_tickets: int
    open_triage: int
    triage_age_minutes: int
    stuck_flagged: int = 0
    stuck_escalated: int = 0
    by_arm: dict[str, ArmMetrics]


class DecisionReport(BaseModel):
    """Synthetic-only pilot decision and the rules that drove the verdict."""

    verdict: str
    rules: dict[str, bool]
    failed_rules: list[str]
    resolution_mean_difference_ci: dict[str, float | int | None]
    reopen_difference_ci: dict[str, float | int | None]
    reopen_difference: float | None
    synthetic: bool = True
    label: str = "Synthetic data - no real accuracy or effect is claimed"