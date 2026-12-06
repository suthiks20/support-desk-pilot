"""Shared routing-threshold selection and break-even helpers."""

from collections.abc import Iterable

from app.constants import HIGH_CONFIDENCE


def derive_break_even(p_h: float, t_hours: float, d_hours: float) -> float:
    """Return the confidence break-even p_h - t/d."""

    if d_hours <= 0:
        raise ValueError("d_hours must be greater than zero")
    return p_h - t_hours / d_hours


def choose_medium_threshold(p_h: float = 0.80, t_hours: float = 1.0, d_hours: float = 10.0) -> float:
    """Use break-even directly, without a 0.75 floor."""

    return round(derive_break_even(p_h, t_hours, d_hours), 4)


def resolve_confidence_thresholds(
    sweep: Iterable[dict[str, float | int]] | None = None,
    *,
    p_h: float = 0.80,
    t_hours: float = 1.0,
    d_hours: float = 10.0,
    configured_high: float | None = None,
    configured_medium: float | None = None,
    artifact_thresholds: dict[str, float] | None = None,
    default_high: float = HIGH_CONFIDENCE,
) -> tuple[float, float]:
    """Resolve the single high/medium pair used by training, routing, and reports."""

    artifact_thresholds = artifact_thresholds or {}
    high = configured_high if configured_high is not None else artifact_thresholds.get("high")
    if high is None:
        high = (
            choose_high_threshold(sweep, choose_medium_threshold(p_h, t_hours, d_hours))
            if sweep is not None
            else default_high
        )
    medium = configured_medium
    if medium is None:
        medium = artifact_thresholds.get("medium")
    if medium is None:
        medium = choose_medium_threshold(p_h, t_hours, d_hours)
    if high <= medium:
        raise ValueError("High confidence threshold must exceed the medium threshold")
    return float(high), float(medium)


def confidence_band_metrics(
    confidences: list[float],
    correct: list[bool],
    high_threshold: float,
    medium_threshold: float,
) -> dict[str, dict[str, float | int]]:
    """Calculate hold-out coverage and precision for one shared threshold pair."""

    if len(confidences) != len(correct):
        raise ValueError("Confidence and correctness hold-out arrays must have equal length")
    if high_threshold <= medium_threshold:
        raise ValueError("High confidence threshold must exceed the medium threshold")
    result: dict[str, dict[str, float | int]] = {}
    for band in ("high", "medium", "low"):
        if band == "high":
            indexes = [index for index, value in enumerate(confidences) if value >= high_threshold]
        elif band == "medium":
            indexes = [
                index
                for index, value in enumerate(confidences)
                if medium_threshold <= value < high_threshold
            ]
        else:
            indexes = [index for index, value in enumerate(confidences) if value < medium_threshold]
        count = len(indexes)
        share = count / len(confidences) if confidences else 0.0
        result[band] = {
            "count": count,
            "share": round(share, 4),
            "precision": round(sum(correct[index] for index in indexes) / count, 4) if count else 0.0,
            "coverage": round(share, 4),
        }
    return result


def choose_high_threshold(
    sweep: Iterable[dict[str, float | int]],
    medium_threshold: float = 0.70,
) -> float:
    """Choose qualifying HIGH coverage closest to 35% above MEDIUM."""

    candidates = [
        row
        for row in sweep
        if float(row["threshold"]) > medium_threshold
        and float(row["precision"]) >= 0.90
        and float(row["coverage"]) >= 0.30
    ]
    if not candidates:
        raise ValueError("Hold-out sweep has no threshold meeting HIGH precision and coverage requirements")
    selected = min(
        candidates,
        key=lambda row: (
            abs(float(row["coverage"]) - 0.35),
            float(row["threshold"]),
        ),
    )
    return float(selected["threshold"])
