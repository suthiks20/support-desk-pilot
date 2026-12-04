"""Tests for deck-calibrated impact calculator defaults and assumptions."""


def test_deck_scenario_calculator_outputs_and_overlap_sensitivity():
    """Planning, conservative, optimistic, and sensitivity values match the deck."""

    from app.services.calculator import calculate_impact

    planning = calculate_impact()
    assert planning["gross_savings_hours"] == 6.24
    assert planning["net_savings_hours"] == 4.99
    assert abs(planning["pilot_result_hours"] - 18.27) <= 0.05
    assert abs(planning["desk_wide_result_hours"] - 13.4) <= 0.05
    assert [row["pilot_result_hours"] for row in planning["overlap_sensitivity"]] == [17.02, 18.27, 19.52]

    conservative = calculate_impact("conservative")
    assert conservative["components"]["routing"] == 1.18
    optimistic = calculate_impact("optimistic")
    assert optimistic["gross_savings_hours"] == 10.31
    assert optimistic["net_savings_hours"] == 8.25
    assert abs(optimistic["pilot_result_hours"] - 15.0) <= 0.05

    assert planning["other_tickets"] == 8500
    remaining_result = (
        planning["pilot_result_hours"] * planning["pilot_tickets"]
        + (planning["baseline_hours"] - planning["other_tickets_cut_hours"]) * planning["other_tickets"]
    ) / (planning["pilot_tickets"] + planning["other_tickets"])
    assert abs(remaining_result - planning["target_hours"]) < 0.01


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
    assert body["calculation"]["pilot_result_hours"] == 16.48
