"""Classifier week-six deployment gate helpers."""

from typing import Any


def evaluate_week6_gate(artifact: dict[str, Any] | None) -> dict[str, object]:
    """Evaluate high-band coverage and precision from a model artifact."""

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
