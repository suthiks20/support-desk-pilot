"""Deck-calibrated impact calculator for synthetic planning scenarios."""

BASELINE_HOURS = 23.26
PILOT_TICKETS = 3_500
OTHER_TICKETS = 8_500
TOTAL_TICKETS = PILOT_TICKETS + OTHER_TICKETS
# Calibrated to the deck's 13.4h planning estimate; it is not learned from seed data.
DESK_WIDE_EXPANSION = 1.975

SCENARIOS: dict[str, dict[str, float]] = {
    "conservative": {
        "routing_savings_hours": 1.18,
        "approval_savings_hours": 0.0,
        "stuck_savings_hours": 0.0,
        "repeat_savings_hours": 0.0,
        "overlap_percent": 20.0,
    },
    "planning": {
        "routing_savings_hours": 2.46,
        "approval_savings_hours": 2.19,
        "stuck_savings_hours": 1.20,
        "repeat_savings_hours": 0.39,
        "overlap_percent": 20.0,
    },
    "optimistic": {
        "routing_savings_hours": 4.14,
        "approval_savings_hours": 3.20,
        "stuck_savings_hours": 2.40,
        "repeat_savings_hours": 0.57,
        "overlap_percent": 20.0,
    },
}


def calculate_impact(
    scenario: str = "planning",
    overlap_percent: float | None = None,
    routing_savings_hours: float | None = None,
    approval_savings_hours: float | None = None,
    stuck_savings_hours: float | None = None,
    repeat_savings_hours: float | None = None,
    target_hours: float = 10.0,
) -> dict[str, object]:
    """Calculate scenario savings and deck-calibrated rollout estimates."""

    if scenario not in SCENARIOS:
        raise ValueError(f"Unknown calculator scenario: {scenario}")
    defaults = SCENARIOS[scenario]
    components = {
        "routing": routing_savings_hours if routing_savings_hours is not None else defaults["routing_savings_hours"],
        "approval": approval_savings_hours if approval_savings_hours is not None else defaults["approval_savings_hours"],
        "stuck": stuck_savings_hours if stuck_savings_hours is not None else defaults["stuck_savings_hours"],
        "repeat": repeat_savings_hours if repeat_savings_hours is not None else defaults["repeat_savings_hours"],
    }
    overlap = overlap_percent if overlap_percent is not None else defaults["overlap_percent"]
    gross_savings = sum(components.values())
    net_savings = gross_savings * (1 - overlap / 100)
    pilot_result = BASELINE_HOURS - net_savings
    desk_wide_result = BASELINE_HOURS - net_savings * DESK_WIDE_EXPANSION
    remaining_hours = (target_hours * TOTAL_TICKETS - pilot_result * PILOT_TICKETS) / OTHER_TICKETS
    other_cut_hours = max(0.0, BASELINE_HOURS - remaining_hours)

    return {
        "scenario": scenario,
        "overlap_percent": overlap,
        "baseline_hours": BASELINE_HOURS,
        "components": {name: round(value, 2) for name, value in components.items()},
        "gross_savings_hours": round(gross_savings, 2),
        "net_savings_hours": round(net_savings, 2),
        "pilot_result_hours": round(pilot_result, 2),
        "pilot_reduction_percent": round(net_savings / BASELINE_HOURS * 100, 2),
        "desk_wide_result_hours": round(desk_wide_result, 2),
        "pilot_tickets": PILOT_TICKETS,
        "other_tickets": OTHER_TICKETS,
        "target_hours": target_hours,
        "other_tickets_cut_hours": round(other_cut_hours, 2),
        "other_tickets_cut_percent": round(other_cut_hours / BASELINE_HOURS * 100, 2),
        "overlap_sensitivity": [
            {
                "overlap_percent": sensitivity,
                "pilot_result_hours": round(BASELINE_HOURS - gross_savings * (1 - sensitivity / 100), 2),
            }
            for sensitivity in (0, 20, 40)
        ],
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
