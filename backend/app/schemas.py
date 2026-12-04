"""Validated API request and response shapes."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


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
    confidence: float | None
    confidence_band: str | None
    created_at: datetime
    updated_at: datetime