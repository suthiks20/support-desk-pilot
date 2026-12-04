"""Synthetic impact calculator API."""

from typing import Literal

from fastapi import APIRouter, Query

from app.services.calculator import calculator_defaults, calculate_impact

router = APIRouter(tags=["impact calculator"])


@router.get("/calculator")
def read_calculator(
    scenario: Literal["conservative", "planning", "optimistic"] = "planning",
    overlap_percent: float = Query(default=20, ge=0, le=40),
    routing_savings_hours: float | None = Query(default=None, ge=0, le=20),
    approval_savings_hours: float | None = Query(default=None, ge=0, le=20),
    stuck_savings_hours: float | None = Query(default=None, ge=0, le=20),
    repeat_savings_hours: float | None = Query(default=None, ge=0, le=20),
    target_hours: float = Query(default=10, gt=0, le=23.26),
) -> dict[str, object]:
    """Return scenario definitions and an estimate for the selected slider values."""

    defaults = calculator_defaults()
    defaults["calculation"] = calculate_impact(
        scenario=scenario,
        overlap_percent=overlap_percent,
        routing_savings_hours=routing_savings_hours,
        approval_savings_hours=approval_savings_hours,
        stuck_savings_hours=stuck_savings_hours,
        repeat_savings_hours=repeat_savings_hours,
        target_hours=target_hours,
    )
    return defaults
