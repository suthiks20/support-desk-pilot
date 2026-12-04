"""Treatment and control routing decisions for newly submitted tickets."""

import re
from dataclasses import dataclass

from app.classifier import predict_team

HIGH_CONFIDENCE = 0.90
MEDIUM_CONFIDENCE = 0.75
HUMAN_TRIAGE = "Human Triage"
SENSITIVE_TERMS = re.compile(
    r"\b(?:hr|human resources|harassment|payroll|security incident|phishing|malware|breach|grant access|admin change)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class RouteResult:
    """Resolved routing metadata stored on the ticket and decision audit row."""

    assigned_team: str
    suggested_team: str
    confidence: float | None
    confidence_band: str
    decision_type: str
    model_version: str | None


def route_ticket(category: str, text: str, experiment_arm: str) -> RouteResult:
    """Apply legacy routing for control, then rules and confidence gates for treatment."""

    if experiment_arm == "control":
        legacy_team = "Network Access" if category == "VPN access" else "General Service Desk"
        return RouteResult(legacy_team, legacy_team, None, "control", "legacy_category", None)

    if SENSITIVE_TERMS.search(text):
        return RouteResult(HUMAN_TRIAGE, HUMAN_TRIAGE, None, "low", "sensitive_triage", None)

    if category == "VPN access" and re.search(r"\b(?:vpn|virtual private network)\b", text, re.IGNORECASE):
        return RouteResult("Network Access", "Network Access", None, "rule", "obvious_rule", "rules-v1")

    prediction = predict_team(text)
    if prediction is None:
        return RouteResult(HUMAN_TRIAGE, HUMAN_TRIAGE, None, "low", "model_unavailable", None)

    suggested_team, confidence, model_version = prediction
    if confidence >= HIGH_CONFIDENCE:
        return RouteResult(suggested_team, suggested_team, confidence, "high", "auto_route", model_version)
    if confidence >= MEDIUM_CONFIDENCE:
        return RouteResult(suggested_team, suggested_team, confidence, "medium", "flagged_route", model_version)
    return RouteResult(HUMAN_TRIAGE, suggested_team, confidence, "low", "confidence_triage", model_version)