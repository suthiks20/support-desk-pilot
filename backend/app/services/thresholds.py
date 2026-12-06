"""Shared routing-threshold selection and break-even helpers."""

from typing import Iterable


def derive_break_even(p_h: float, t_hours: float, d_hours: float) -> float:
    """Return the confidence break-even p_h - t/d."""

    if d_hours <= 0:
        raise ValueError("d_hours must be greater than zero")
    return p_h - t_hours / d_hours


def choose_medium_threshold(p_h: float = 0.80, t_hours: float = 1.0, d_hours: float = 10.0) -> float:
    """Use break-even directly, without a 0.75 floor."""

    return round(derive_break_even(p_h, t_hours, d_hours), 4)


def choose_high_threshold(
    sweep: Iterable[dict[str, float | int]],
    medium_threshold: float = 0.70,
) -> float:
    """Choose the lowest qualifying HIGH threshold above MEDIUM."""

    candidates = sorted(
        (row for row in sweep if float(row["threshold"]) > medium_threshold),
        key=lambda row: float(row["threshold"]),
    )
    for index, row in enumerate(candidates):
        coverage = float(row["coverage"])
        precision = float(row["precision"])
        if precision >= 0.90 and coverage >= 0.30:
            if coverage > 0.40 and index + 1 < len(candidates):
                next_row = candidates[index + 1]
                if float(next_row["precision"]) >= 0.90 and float(next_row["coverage"]) >= 0.30:
                    return float(next_row["threshold"])
            return float(row["threshold"])
    return 0.95
