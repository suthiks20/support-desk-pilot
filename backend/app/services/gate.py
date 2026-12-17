"""Classifier week-six deployment gate helpers."""

from typing import Any

from sqlalchemy.orm import Session

from app.classifier import load_classifier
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
    texts: list[str] = []
    actual_teams: list[str] = []
    for ticket in tickets:
        actual = ticket.fixed_by_team or ticket.closing_team
        if actual is None:
            continue
        actual_teams.append(actual)
        texts.append(
            build_routing_text(
                ticket.category,
                ticket.title,
                ticket.need_answer,
                ticket.affected_answer,
                ticket.blocked_answer,
                ticket.description,
            )
        )
    sample_count = len(texts)
    predictions: list[tuple[float, bool]] = []
    artifact = load_classifier()
    if artifact is not None and texts:
        # One batched call: predicting ticket by ticket is far too slow on a small server.
        model = artifact["model"]
        for probabilities, actual in zip(model.predict_proba(texts), actual_teams):
            best_index = int(probabilities.argmax())
            confidence = float(probabilities[best_index])
            if confidence >= high_threshold:
                predictions.append((confidence, str(model.classes_[best_index]) == actual))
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