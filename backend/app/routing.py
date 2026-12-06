"""Treatment and control routing decisions for newly submitted tickets."""

import re
from dataclasses import dataclass

from app.classifier import predict_team, predict_top_teams
from app.constants import HIGH_CONFIDENCE, MEDIUM_CONFIDENCE
from app.models import RoutingSettings
from app.services.thresholds import resolve_confidence_thresholds
from sqlalchemy.orm import Session

HUMAN_TRIAGE = "Human Triage"
SENSITIVE_TERMS = re.compile(
    r"\b(?:hr|human resources|harassment|payroll|security incident|phishing|malware|breach|grant access|admin change)\b",
    re.IGNORECASE,
)
ADMIN_CHANGE_TERMS = re.compile(r"\b(?:admin change|admin access|elevat\w+ privilege|sudo access|change admin role)\b", re.IGNORECASE)
ACCESS_GRANT_TERMS = re.compile(
    r"\b(?:grant|provide|give|request|need|add me|add user|provision)\b.{0,40}\b(?:access|permission|membership|group|role)\b",
    re.IGNORECASE,
)
KNOWN_SUPPORT_TERMS = re.compile(
    r"\b(?:error|fail(?:ed|s|ing)?|disconnect\w*|cannot|can't|unable|not working|issue|broken|unavailable|crash\w*|install\w*)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class RouteResult:
    """Resolved routing metadata stored on the ticket and decision audit row."""

    assigned_team: str
    suggested_team: str
    confidence: float | None
    confidence_band: str | None
    decision_type: str
    model_version: str | None
    suggestions: tuple[tuple[str, float], ...] = ()


def get_confidence_thresholds(db: Session) -> tuple[float, float]:
    """Resolve the shared routing thresholds from settings or the trained artifact."""

    settings = db.get(RoutingSettings, 1)
    if settings is not None:
        return resolve_confidence_thresholds(
            p_h=settings.p_h,
            t_hours=settings.t_hours,
            d_hours=settings.d_hours,
            configured_high=settings.high_threshold,
            configured_medium=settings.medium_threshold,
        )

    from app.classifier import load_classifier

    artifact = load_classifier()
    metrics = artifact["metrics"] if artifact is not None else {}
    sweep = metrics.get("threshold_sweep")
    return resolve_confidence_thresholds(
        sweep=sweep if isinstance(sweep, list) and sweep else None,
        artifact_thresholds=metrics.get("thresholds"),
    )


def initialize_routing_settings(db: Session) -> RoutingSettings:
    """Create the default settings row using the trained artifact's thresholds."""

    settings = db.get(RoutingSettings, 1)
    if settings is not None:
        return settings

    from app.classifier import load_classifier

    artifact = load_classifier()
    metrics = artifact["metrics"] if artifact is not None else {}
    sweep = metrics.get("threshold_sweep")
    high, medium = resolve_confidence_thresholds(
        sweep=sweep if isinstance(sweep, list) and sweep else None,
        artifact_thresholds=metrics.get("thresholds"),
    )
    settings = RoutingSettings(
        id=1,
        high_threshold=high,
        medium_threshold=medium,
        p_h=0.80,
        t_hours=1.0,
        d_hours=10.0,
    )
    db.add(settings)
    db.commit()
    return settings


def get_break_even(db: Session) -> float:
    """Return the confidence break-even from human accuracy and routing costs."""

    settings = db.get(RoutingSettings, 1)
    if settings is None:
        return 0.80 - 1.0 / 10.0
    if settings.d_hours <= 0:
        raise ValueError("Routing extra-hours cost must be greater than zero")
    return settings.p_h - settings.t_hours / settings.d_hours


def get_shadow_mode(db: Session) -> bool:
    """Return whether model suggestions should remain in human shadow review."""

    settings = db.get(RoutingSettings, 1)
    return settings.shadow_mode if settings is not None else True


def classify_action_type(text: str) -> str:
    """Conservatively classify privileged intent; ambiguous action stays unknown."""

    if ADMIN_CHANGE_TERMS.search(text):
        return "admin_change"
    if ACCESS_GRANT_TERMS.search(text):
        return "access_grant"
    if KNOWN_SUPPORT_TERMS.search(text):
        return "standard_support"
    return "unknown"


def route_ticket(
    category: str,
    text: str,
    experiment_arm: str,
    high_threshold: float = HIGH_CONFIDENCE,
    medium_threshold: float = MEDIUM_CONFIDENCE,
    legacy_other_team: str = "Endpoint Support",
    shadow_mode: bool = True,
) -> RouteResult:
    """Apply category-only routing for control, then rules and confidence gates for treatment."""

    if experiment_arm == "control":
        legacy_team = "Network Access" if category == "VPN access" else legacy_other_team
        return RouteResult(legacy_team, legacy_team, None, None, "legacy", None)

    if SENSITIVE_TERMS.search(text):
        return RouteResult(HUMAN_TRIAGE, HUMAN_TRIAGE, None, "low", "sensitive_triage", None)

    if category == "VPN access" and re.search(r"\b(?:vpn|virtual private network)\b", text, re.IGNORECASE):
        return RouteResult("Network Access", "Network Access", None, "rule", "obvious_rule", "rules-v1")

    prediction = predict_team(text)
    if prediction is None:
        return RouteResult(HUMAN_TRIAGE, HUMAN_TRIAGE, None, "low", "model_unavailable", None)

    suggested_team, confidence, model_version = prediction
    if shadow_mode:
        return RouteResult(HUMAN_TRIAGE, suggested_team, confidence, "low", "shadow_mode_triage", model_version, tuple(predict_top_teams(text)))
    if confidence >= high_threshold:
        return RouteResult(suggested_team, suggested_team, confidence, "high", "auto_route", model_version, tuple(predict_top_teams(text)))
    if confidence >= medium_threshold:
        return RouteResult(suggested_team, suggested_team, confidence, "medium", "flagged_route", model_version, tuple(predict_top_teams(text)))
    return RouteResult(HUMAN_TRIAGE, suggested_team, confidence, "low", "confidence_triage", model_version, tuple(predict_top_teams(text)))