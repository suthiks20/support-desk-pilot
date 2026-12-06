"""Tests for deck-calibrated impact calculator defaults and assumptions."""


def test_deck_scenario_calculator_outputs_and_overlap_sensitivity():
    """The v10 formula reproduces the deck Appendix B scenarios."""

    from app.services.calculator import calculate_impact

    planning = calculate_impact("planning")
    assert abs(planning["components"]["routing"] - 3.1) <= 0.05
    assert abs(planning["components"]["approval"] - 2.2) <= 0.05
    assert abs(planning["components"]["idle"] - 1.2) <= 0.05
    assert abs(planning["gross_savings_hours"] - 6.5) <= 0.05
    assert abs(planning["net_savings_hours"] - 5.2) <= 0.05
    assert abs(planning["pilot_result_hours"] - 18.1) <= 0.1
    assert abs(planning["desk_pilot_only_result_hours"] - 15.5) <= 0.1
    assert abs(planning["desk_rolled_out_result_hours"] - 13.2) <= 0.1
    assert abs(planning["other_tickets_cut_percent"] - 54) <= 1
    assert abs(planning["desk_wide_misroute_percent"] - 17.8) <= 1
    sensitivity = [row["pilot_result_hours"] for row in planning["overlap_sensitivity"]]
    assert all(abs(actual - expected) <= 0.1 for actual, expected in zip(sensitivity, [16.8, 18.1, 19.4], strict=True))

    conservative = calculate_impact("conservative")
    assert abs(conservative["components"]["routing"] - 1.8) <= 0.1
    assert abs(conservative["components"]["approval"] - 1.1) <= 0.1
    assert abs(conservative["components"]["idle"] - 0.5) <= 0.1
    assert abs(conservative["gross_savings_hours"] - 3.3) <= 0.1
    assert abs(conservative["net_savings_hours"] - 2.7) <= 0.1
    assert abs(conservative["pilot_result_hours"] - 20.6) <= 0.1
    assert abs(conservative["desk_pilot_only_result_hours"] - 16.3) <= 0.1
    assert abs(conservative["desk_rolled_out_result_hours"] - 15.1) <= 0.1
    assert abs(conservative["other_tickets_cut_percent"] - 61) <= 1

    optimistic = calculate_impact("optimistic")
    assert abs(optimistic["components"]["routing"] - 6.7) <= 0.1
    assert abs(optimistic["components"]["approval"] - 3.2) <= 0.1
    assert abs(optimistic["components"]["idle"] - 2.4) <= 0.1
    assert abs(optimistic["gross_savings_hours"] - 12.3) <= 0.1
    assert abs(optimistic["net_savings_hours"] - 9.9) <= 0.1
    assert abs(optimistic["pilot_result_hours"] - 13.4) <= 0.1
    assert abs(optimistic["desk_pilot_only_result_hours"] - 14.2) <= 0.1
    assert abs(optimistic["desk_rolled_out_result_hours"] - 9.8) <= 0.1
    assert abs(optimistic["other_tickets_cut_percent"] - 41) <= 1
    assert optimistic["desk_rolled_out_result_hours"] >= 9.5


def test_calculator_endpoint_accepts_slider_values(client):
    """The public endpoint returns synthetic calculations for adjusted sliders."""

    response = client.get(
        "/calculator",
        params={"scenario": "planning", "overlap_percent": 0, "routing_savings_hours": 3.0},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["synthetic"] is True
    assert body["calculation"]["components"]["routing"] == 3.0
    assert body["calculation"]["overlap_percent"] == 0
    assert body["calculation"]["pilot_result_hours"] == 16.87


def test_v12_approval_access_share_swap_threshold_and_funding_floor():
    """Planning approval savings reconcile 8h access wait and 3.5h swap threshold."""

    from app.services.calculator import calculate_impact

    planning = calculate_impact("planning")
    assert abs(planning["components"]["approval"] - 2.19) <= 0.02
    assert abs(planning["removed_wait_per_vpn_ticket"] - 4.8) <= 0.02
    assert abs(planning["approval_wait_per_access_ticket"] - 8.0) <= 0.02
    assert abs(planning["funding_floor_per_vpn_before_overlap"] - 2.19) <= 0.02
    assert abs(planning["funding_floor_per_vpn_after_overlap"] - 2.74) <= 0.02
    assert abs(planning["lever_hours_at_swap_threshold_before_overlap"] - 1.5995) <= 0.02
    assert abs(planning["lever_hours_at_swap_threshold_after_overlap"] - 1.28) <= 0.02
    assert "funding-floor equivalent" in planning["funding_floor_note"]
    assert abs(planning["approval_dropped_result_hours"] - 19.81) <= 0.1
    assert abs(planning["approval_dropped_and_d_halved_result_hours"] - 21.06) <= 0.1
