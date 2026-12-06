"""Classifier week-six deployment gate helpers."""

from typing import Any

from sqlalchemy.orm import Session

from app.classifier import predict_team
from app.ml.text import build_routing_text
from app.models import Ticket


def evaluate_week6_gate(artifact: dict[str, Any] | None) -> dict[str, object]:
    """Evaluate high-band coverage and precision from persisted model metrics."""

    if artifact is None:
        return {
            "synthetic": True,
            "passed": False,
            "minimum_coverage": 0.30,
            "minimum_precision": 0.90,
            "coverage": 0.0,
            "precision": None,
            "shadow_mode_default": True,
        }
    high = artifact["metrics"]["confidence_bands"]["high"]
    coverage = float(high["share"])
    precision = float(high["precision"]) if high["count"] else None
    return {
        "synthetic": True,
        "passed": coverage >= 0.30 and precision is not None and precision >= 0.90,
        "minimum_coverage": 0.30,
        "minimum_precision": 0.90,
        "coverage": coverage,
        "precision": precision,
        "shadow_mode_default": True,
    }


def evaluate_closed_ticket_gate(
    db: Session,
    high_threshold: float,
) -> dict[str, object]:
    """Measure high-band coverage and precision from closed synthetic tickets."""

    tickets = (
        db.query(Ticket)
        .filter(Ticket.synthetic.is_(True), Ticket.status == "closed")
        .all()
    )
    predictions: list[tuple[float, bool]] = []
    sample_count = 0
    for ticket in tickets:
        actual = ticket.fixed_by_team or ticket.closing_team
        if actual is None:
            continue
        sample_count += 1
        text = build_routing_text(
            ticket.category,
            ticket.title,
            ticket.need_answer,
            ticket.affected_answer,
            ticket.blocked_answer,
            ticket.description,
        )
        prediction = predict_team(text)
        if prediction is None:
            continue
        team, confidence, _ = prediction
        if confidence >= high_threshold:
            predictions.append((confidence, team == actual))
    high_count = len(predictions)
    coverage = high_count / sample_count if sample_count else 0.0
    precision = sum(correct for _, correct in predictions) / high_count if high_count else None
    return {
        "synthetic": True,
        "passed": coverage >= 0.30 and precision is not None and precision >= 0.90,
        "minimum_coverage": 0.30,
        "minimum_precision": 0.90,
        "coverage": coverage,
        "precision": precision,
        "evaluated_tickets": sample_count,
        "high_band_tickets": high_count,
        "shadow_mode_default": True,
    }
