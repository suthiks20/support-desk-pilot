"""Synthetic impact calculator API."""

from typing import Literal

from fastapi import APIRouter, Query

from app.services.calculator import calculator_defaults, calculate_impact

router = APIRouter(tags=["impact calculator"])


@router.get("/calculator")
def read_calculator(
    scenario: Literal["conservative", "planning", "optimistic"] = "planning",
    overlap_percent: float = Query(default=20, ge=0, le=40),
    volume: float = Query(default=3500, ge=1, le=100000),
    other_volume: float = Query(default=8500, ge=1, le=100000),
    baseline_pilot_hours: float = Query(default=23.26, gt=0, le=100),
    desk_baseline_hours: float = Query(default=17.05, gt=0, le=100),
    m0: float = Query(default=0.396, ge=0, le=1),
    m1: float | None = Query(default=None, ge=0, le=1),
    d: float | None = Query(default=None, ge=0, le=100),
    recovery_factor: float = Query(default=0.5, ge=0, le=1),
    vpn_share: float = Query(default=0.457, ge=0, le=1),
    w: float | None = Query(default=None, ge=0, le=100),
    idle_ladder_hours: float | None = Query(default=None, ge=0, le=100),
    approval_lever: bool = True,
    routing_savings_hours: float | None = Query(default=None, ge=0, le=20),
    approval_savings_hours: float | None = Query(default=None, ge=0, le=20),
    stuck_savings_hours: float | None = Query(default=None, ge=0, le=20),
    repeat_savings_hours: float | None = Query(default=None, ge=0, le=20),
    target_hours: float = Query(default=10, gt=0, le=23.26),
    access_share: float = Query(default=0.60, ge=0, le=1),
    approval_wait_per_access_ticket: float | None = Query(default=None, ge=0, le=100),
    approval_swap_threshold_hours: float = Query(default=3.5, ge=0, le=100),
) -> dict[str, object]:
    """Return scenario definitions and an estimate for the selected slider values."""

    defaults = calculator_defaults()
    defaults["calculation"] = calculate_impact(
        scenario=scenario,
        overlap_percent=overlap_percent,
        volume=volume,
        other_volume=other_volume,
        baseline_pilot_hours=baseline_pilot_hours,
        desk_baseline_hours=desk_baseline_hours,
        m0=m0,
        m1=m1,
        d=d,
        recovery_factor=recovery_factor,
        vpn_share=vpn_share,
        w=w,
        idle_ladder_hours=idle_ladder_hours,
        approval_lever=approval_lever,
        routing_savings_hours=routing_savings_hours,
        approval_savings_hours=approval_savings_hours,
        stuck_savings_hours=stuck_savings_hours,
        repeat_savings_hours=repeat_savings_hours,
        target_hours=target_hours,
        access_share=access_share,
        approval_wait_per_access_ticket=approval_wait_per_access_ticket,
        approval_swap_threshold_hours=approval_swap_threshold_hours,
    )
    return defaults
