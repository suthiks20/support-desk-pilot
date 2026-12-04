"""Employee-cluster bootstrap and pilot go/stop decision rules."""

import math
import random
from collections import defaultdict
from collections.abc import Callable, Mapping
from datetime import datetime, timezone

from app.models import Ticket

Outcome = Callable[[Ticket], float | None]


def _resolution_hours(ticket: Ticket) -> float | None:
    """Return elapsed resolution hours for a closed ticket."""

    if ticket.closed_at is None:
        return None
    start = ticket.created_at.replace(tzinfo=timezone.utc) if ticket.created_at.tzinfo is None else ticket.created_at
    end = ticket.closed_at.replace(tzinfo=timezone.utc) if ticket.closed_at.tzinfo is None else ticket.closed_at
    return max(0.0, (end - start).total_seconds() / 3600)


def _percentile(values: list[float], percentile: float) -> float:
    """Return a deterministic nearest-rank percentile from sorted bootstrap values."""

    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, math.ceil(percentile * len(ordered)) - 1))
    return ordered[index]


def bootstrap_treatment_control_difference(
    tickets: list[Ticket],
    outcome: Outcome = _resolution_hours,
    resamples: int = 2000,
    seed: int = 20261204,
) -> dict[str, float | int | None]:
    """Estimate treatment-minus-control mean and 95% CI by resampling employees."""

    grouped: dict[str, dict[int, list[float]]] = {"treatment": defaultdict(list), "control": defaultdict(list)}
    for ticket in tickets:
        if ticket.experiment_arm not in grouped:
            continue
        value = outcome(ticket)
        if value is not None:
            grouped[ticket.experiment_arm][ticket.employee_user_id].append(value)
    if not grouped["treatment"] or not grouped["control"]:
        return {"estimate": None, "lower": None, "upper": None, "resamples": resamples}

    def average_for(clusters: dict[int, list[float]]) -> float:
        values = [value for cluster in clusters.values() for value in cluster]
        return sum(values) / len(values)

    estimate = average_for(grouped["treatment"]) - average_for(grouped["control"])
    randomizer = random.Random(seed)
    differences: list[float] = []
    for _ in range(resamples):
        means: dict[str, float] = {}
        for arm in ("treatment", "control"):
            clusters = grouped[arm]
            employee_ids = list(clusters)
            sampled_ids = [randomizer.choice(employee_ids) for _ in employee_ids]
            values = [value for employee_id in sampled_ids for value in clusters[employee_id]]
            means[arm] = sum(values) / len(values)
        differences.append(means["treatment"] - means["control"])
    return {
        "estimate": estimate,
        "lower": _percentile(differences, 0.025),
        "upper": _percentile(differences, 0.975),
        "resamples": resamples,
    }


def evaluate_pilot_decision(
    treatment: Mapping[str, float | None],
    control: Mapping[str, float | None],
    resolution_ci: Mapping[str, float | None],
    reopen_ci: Mapping[str, float | None],
    privileged_action_error: bool = False,
    reopen_safety_stop: bool = False,
) -> dict[str, object]:
    """Apply deck primary, experience, guardrail, diagnostic, and safety rules."""

    t_median = treatment.get("median_resolution_hours")
    c_median = control.get("median_resolution_hours")
    t_misroute = treatment.get("misroute_rate")
    t_csat = treatment.get("csat_mean")
    c_csat = control.get("csat_mean")
    t_reopen = treatment.get("reopen_rate")
    c_reopen = control.get("reopen_rate")
    t_ttfca = treatment.get("ttfca_mean_hours")
    t_mean_hours = treatment.get("mean_resolution_hours")
    t_repeat = treatment.get("repeat_contact_rate")

    primary_resolution = bool(
        t_median is not None
        and c_median is not None
        and c_median > 0
        and t_median <= c_median * 0.85
        and resolution_ci.get("upper") is not None
        and resolution_ci["upper"] < 0
    )
    primary_misroute = bool(t_misroute is not None and t_misroute <= 0.20)
    experience_below_control = bool(t_csat is not None and c_csat is not None and t_csat < c_csat)
    experience_target = bool(t_csat is not None and c_csat is not None and t_csat >= c_csat + 0.2)
    reopen_difference = (t_reopen - c_reopen) if t_reopen is not None and c_reopen is not None else None
    reopen_upper = reopen_ci.get("upper")
    experience_guardrail = not experience_below_control
    reopen_guardrail = reopen_upper is not None and reopen_upper <= 0.03
    routing_not_main_leak = bool(t_ttfca is not None and t_mean_hours is not None and t_ttfca < 0.15 * t_mean_hours)
    repeat_target = bool(t_repeat is not None and t_repeat <= 0.20)
    safety_stop = privileged_action_error or reopen_safety_stop
    guardrail_failure = not reopen_guardrail or experience_below_control

    if safety_stop or guardrail_failure:
        verdict = "STOP"
    elif primary_resolution and primary_misroute:
        verdict = "SCALE"
    elif primary_resolution or primary_misroute:
        verdict = "ITERATE"
    else:
        verdict = "STOP"

    rules = {
        "primary_resolution": primary_resolution,
        "primary_misroute": primary_misroute,
        "experience_target": experience_target,
        "experience_guardrail": experience_guardrail,
        "experience_below_control": experience_below_control,
        "reopen_guardrail": reopen_guardrail,
        "ttfca_diagnostic_50_percent": bool(
            t_ttfca is not None and control.get("ttfca_mean_hours") is not None and t_ttfca <= 0.5 * control["ttfca_mean_hours"]
        ),
        "routing_not_main_leak": routing_not_main_leak,
        "repeat_contact_target": repeat_target,
        "privileged_action_error": privileged_action_error,
        "reopen_safety_stop": reopen_safety_stop,
    }
    failed_rules = [name for name, passed in rules.items() if isinstance(passed, bool) and not passed]
    return {
        "verdict": verdict,
        "rules": rules,
        "failed_rules": failed_rules,
        "resolution_mean_difference_ci": dict(resolution_ci),
        "reopen_difference_ci": dict(reopen_ci),
        "reopen_difference": reopen_difference,
        "synthetic": True,
        "label": "Synthetic data - no real accuracy or effect is claimed",
    }