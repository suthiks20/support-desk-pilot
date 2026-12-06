"""V10 planning calculator for the Support Desk synthetic deck."""

BASELINE_HOURS = 23.26
DESK_BASELINE_HOURS = 17.05
PILOT_TICKETS = 3_500
OTHER_TICKETS = 8_500
TOTAL_TICKETS = 12_000
M0 = 0.396
VPN_SHARE = 0.457
RECOVERY_FACTOR = 0.5

SCENARIOS: dict[str, dict[str, float]] = {
    "conservative": {"m1": 0.20, "d": 6.0, "w": 2.4, "idle": 0.5, "overlap": 20.0},
    "planning": {"m1": 0.17, "d": 10.0, "w": 4.8, "idle": 1.2, "overlap": 20.0},
    "optimistic": {"m1": 0.12, "d": 20.0, "w": 7.0, "idle": 2.4, "overlap": 20.0},
}


def calculate_impact(
    scenario: str = "planning",
    overlap_percent: float | None = None,
    volume: float | None = None,
    other_volume: float | None = None,
    baseline_pilot_hours: float | None = None,
    desk_baseline_hours: float | None = None,
    m0: float | None = None,
    m1: float | None = None,
    d: float | None = None,
    recovery_factor: float | None = None,
    vpn_share: float | None = None,
    w: float | None = None,
    idle_ladder_hours: float | None = None,
    approval_lever: bool = True,
    routing_savings_hours: float | None = None,
    approval_savings_hours: float | None = None,
    stuck_savings_hours: float | None = None,
    repeat_savings_hours: float | None = None,
    target_hours: float = 10.0,
    access_share: float | None = None,
    approval_wait_per_access_ticket: float | None = None,
    approval_swap_threshold_hours: float = 3.5,
) -> dict[str, object]:
    """Calculate routing, approval, idle, pilot, desk, and belief estimates."""

    if scenario not in SCENARIOS:
        raise ValueError(f"Unknown calculator scenario: {scenario}")
    defaults = SCENARIOS[scenario]
    pilot_volume = volume if volume is not None else PILOT_TICKETS
    other_volume = other_volume if other_volume is not None else OTHER_TICKETS
    total_volume = pilot_volume + other_volume
    pilot_baseline = baseline_pilot_hours if baseline_pilot_hours is not None else BASELINE_HOURS
    desk_baseline = desk_baseline_hours if desk_baseline_hours is not None else DESK_BASELINE_HOURS
    initial_misroute = m0 if m0 is not None else M0
    final_misroute = m1 if m1 is not None else defaults["m1"]
    delay_cost = d if d is not None else defaults["d"]
    recovery = recovery_factor if recovery_factor is not None else RECOVERY_FACTOR
    vpn_fraction = vpn_share if vpn_share is not None else VPN_SHARE
    approval_wait = w if w is not None else defaults["w"]
    access_fraction = access_share if access_share is not None else 0.60
    wait_per_access = (
        approval_wait_per_access_ticket
        if approval_wait_per_access_ticket is not None
        else (8.0 if scenario == "planning" else 4.0 if scenario == "conservative" else 11.7)
    )
    idle_savings = idle_ladder_hours if idle_ladder_hours is not None else defaults["idle"]
    overlap = overlap_percent if overlap_percent is not None else defaults["overlap"]

    routing_savings = routing_savings_hours
    if routing_savings is None:
        routing_savings = (
            (initial_misroute - final_misroute) * delay_cost
            + final_misroute * delay_cost * recovery
        )
    approval_savings = 0.0 if not approval_lever else (
        approval_savings_hours
        if approval_savings_hours is not None
        else vpn_fraction * access_fraction * wait_per_access
    )
    removed_wait_per_vpn = vpn_fraction and approval_wait
    funding_floor_per_vpn_before_overlap = 1.0 / vpn_fraction if vpn_fraction else 0.0
    funding_floor_per_vpn_after_overlap = (
        funding_floor_per_vpn_before_overlap / (1 - overlap / 100)
        if overlap < 100 else 0.0
    )
    lever_at_threshold = approval_swap_threshold_hours * vpn_fraction
    lever_at_threshold_after_overlap = lever_at_threshold * (1 - overlap / 100)
    funding_status = {
        "routing": "FUND" if routing_savings >= 1.0 else "DROP",
        "approval": "FUND" if approval_savings >= 1.0 else "DROP",
        "idle": "FUND" if idle_savings >= 1.0 else "DROP",
    }
    idle_savings = stuck_savings_hours if stuck_savings_hours is not None else idle_savings
    components = {
        "routing": round(routing_savings, 4),
        "approval": round(approval_savings, 4),
        "idle": round(idle_savings, 4),
    }
    gross_savings = routing_savings + approval_savings + idle_savings
    net_savings = gross_savings * (1 - overlap / 100)
    pilot_result = pilot_baseline - net_savings
    other_baseline = (
        desk_baseline * total_volume - pilot_baseline * pilot_volume
    ) / other_volume if other_volume else 0.0
    desk_pilot_only = (
        pilot_result * pilot_volume + other_baseline * other_volume
    ) / total_volume
    desk_rolled_out = desk_baseline * (1 - net_savings / pilot_baseline)
    remaining_other = (
        target_hours * total_volume - pilot_result * pilot_volume
    ) / other_volume if other_volume else other_baseline
    other_cut_hours = max(0.0, other_baseline - remaining_other)
    other_cut_percent = 100 * other_cut_hours / other_baseline if other_baseline else 0.0
    desk_misroute = (
        2924 - (initial_misroute - final_misroute) * pilot_volume
    ) / total_volume * 100

    approval_dropped = gross_savings - approval_savings
    approval_dropped_result = pilot_baseline - approval_dropped * (1 - overlap / 100)
    halved_d_routing = (
        (initial_misroute - final_misroute) * (delay_cost / 2)
        + final_misroute * (delay_cost / 2) * recovery
    )
    approval_dropped_d_halved_result = pilot_baseline - (
        halved_d_routing + idle_savings
    ) * (1 - overlap / 100)
    commit_cut = net_savings * 0.85
    commit_result = pilot_baseline - commit_cut
    stretch_cut = net_savings * 1.30
    stretch_result = pilot_baseline - stretch_cut

    need_routing_a = (pilot_baseline - target_hours) / (
        (initial_misroute - final_misroute)
    )
    need_routing_b = (pilot_baseline - target_hours) / (
        ((initial_misroute - final_misroute) + final_misroute * recovery) * (1 - overlap / 100)
    )
    need_routing_c = (
        pilot_baseline - target_hours
        - (approval_savings + idle_savings) * (1 - overlap / 100)
    ) / (
        ((initial_misroute - final_misroute) + final_misroute * recovery) * (1 - overlap / 100)
    )
    fitted_bound = (pilot_baseline - 3.8) / initial_misroute

    return {
        "scenario": scenario,
        "overlap_percent": overlap,
        "baseline_hours": pilot_baseline,
        "desk_baseline_hours": desk_baseline,
        "m0": initial_misroute,
        "m1": final_misroute,
        "d": delay_cost,
        "w": approval_wait,
        "access_share": access_fraction,
        "approval_wait_per_access_ticket": wait_per_access,
        "removed_wait_per_vpn_ticket": round(approval_wait, 4),
        "approval_swap_threshold_hours": approval_swap_threshold_hours,
        "funding_floor_per_vpn_before_overlap": round(funding_floor_per_vpn_before_overlap, 4),
        "funding_floor_per_vpn_after_overlap": round(funding_floor_per_vpn_after_overlap, 4),
        "lever_hours_at_swap_threshold_before_overlap": round(lever_at_threshold, 4),
        "lever_hours_at_swap_threshold_after_overlap": round(lever_at_threshold_after_overlap, 4),
        "funding_floor_note": "The deck threshold is above the funding-floor equivalent; the lever is still fundable at the threshold.",
        "lever_funding_status": funding_status,
        "idle_ladder_hours": idle_savings,
        "recovery_factor": recovery,
        "vpn_share": vpn_fraction,
        "approval_lever_enabled": approval_lever,
        "components": components,
        "gross_savings_hours": round(gross_savings, 2),
        "net_savings_hours": round(net_savings, 2),
        "pilot_result_hours": round(pilot_result, 2),
        "pilot_reduction_percent": round(net_savings / BASELINE_HOURS * 100, 2),
        "desk_pilot_only_result_hours": round(desk_pilot_only, 2),
        "desk_rolled_out_result_hours": round(desk_rolled_out, 2),
        "desk_wide_misroute_percent": round(desk_misroute, 1),
        "pilot_tickets": pilot_volume,
        "other_tickets": other_volume,
        "target_hours": target_hours,
        "other_tickets_cut_hours": round(other_cut_hours, 2),
        "other_tickets_cut_percent": round(other_cut_percent, 1),
        "overlap_sensitivity": [
            {
                "overlap_percent": sensitivity,
                "pilot_result_hours": round(pilot_baseline - gross_savings * (1 - sensitivity / 100), 2),
            }
            for sensitivity in (0, 20, 40)
        ],
        "approval_dropped_result_hours": round(approval_dropped_result, 2),
        "approval_dropped_and_d_halved_result_hours": round(approval_dropped_d_halved_result, 2),
        "commit_result_hours": round(commit_result, 2),
        "stretch_result_hours": round(stretch_result, 2),
        "need_to_believe": {
            "routing_only_no_overlap_no_recovery": round(max(0.0, need_routing_a), 1),
            "routing_only_with_overlap_and_recovery": round(max(0.0, need_routing_b), 1),
            "all_levers_with_overlap_and_recovery": round(max(0.0, need_routing_c), 1),
            "fitted_line_bound": round(fitted_bound, 1),
        },
        "planning_banner": "Planning model - placeholders until week-2 probes, not measured impact",
    }


def calculator_defaults() -> dict[str, object]:
    """Return labels and editable baseline assumptions for the calculator UI."""

    return {
        "synthetic": True,
        "label": "Deck-calibrated planning model - not measured impact",
        "baseline_hours": BASELINE_HOURS,
        "scenario_inputs": SCENARIOS,
        "scenario_labels": {
            "conservative": "Conservative (20% / 6h)",
            "planning": "Planning (15% / 10h)",
            "optimistic": "Optimistic",
        },
        "calculation": calculate_impact(),
    }
