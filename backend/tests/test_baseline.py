"""Statistical verification of the synthetic deck-aligned baseline seed."""

from collections import Counter
from statistics import mean, stdev

from scipy.stats import ttest_ind

from app.models import ApprovalRequest, Ticket
from app.seed import baseline_summary, populate_database, seed_if_empty


def test_baseline_matches_deck_targets_and_has_no_arm_difference(db_session):
    """The baseline matches category, resolution, misroute, CSAT, reopen and arm targets."""

    populate_database(db_session, "local-baseline-test-password", ticket_count=3500)
    tickets = db_session.query(Ticket).filter_by(scenario="baseline").all()
    assert len(tickets) == 3500
    assert sum(ticket.category == "Other / unclear" for ticket in tickets) == 1900
    assert sum(ticket.category == "VPN access" for ticket in tickets) == 1600
    assert sum(ticket.experiment_arm == "treatment" for ticket in tickets) == 2800
    assert sum(ticket.experiment_arm == "control" for ticket in tickets) == 700

    rows = baseline_summary(db_session)
    by_key = {(row["arm"], row["category"]): row for row in rows}
    assert by_key[("treatment", "Other / unclear")]["tickets"] == 1520
    assert by_key[("control", "Other / unclear")]["tickets"] == 380
    assert by_key[("treatment", "VPN access")]["tickets"] == 1280
    assert by_key[("control", "VPN access")]["tickets"] == 320
    assert 0.455 <= by_key[("treatment", "Other / unclear")]["misroute_rate"] <= 0.465
    assert 0.315 <= by_key[("treatment", "VPN access")]["misroute_rate"] <= 0.325
    assert 0.455 <= by_key[("control", "Other / unclear")]["misroute_rate"] <= 0.465
    assert 0.315 <= by_key[("control", "VPN access")]["misroute_rate"] <= 0.325
    assert abs(sum(row["misroutes"] for row in rows) / 3500 - 0.396) < 0.002
    assert 25.9 <= by_key[("treatment", "Other / unclear")]["mean_hours"] <= 26.1
    assert 19.9 <= by_key[("treatment", "VPN access")]["mean_hours"] <= 20.1
    assert 25.9 <= by_key[("control", "Other / unclear")]["mean_hours"] <= 26.1
    assert 19.9 <= by_key[("control", "VPN access")]["mean_hours"] <= 20.1

    arm_hours = {
        arm: [
            (ticket.closed_at - ticket.created_at).total_seconds() / 3600
            for ticket in tickets
            if ticket.experiment_arm == arm
        ]
        for arm in ("treatment", "control")
    }
    treatment_mean = mean(arm_hours["treatment"])
    control_mean = mean(arm_hours["control"])
    assert abs(treatment_mean - control_mean) < 0.01
    assert ttest_ind(arm_hours["treatment"], arm_hours["control"], equal_var=False).pvalue > 0.05
    assert 23.25 <= mean([value for values in arm_hours.values() for value in values]) <= 23.27
    assert abs(sum(value for values in arm_hours.values() for value in values) - 81400) < 0.1
    assert 13.0 <= stdev([value for values in arm_hours.values() for value in values]) <= 17.0

    other_teams = Counter(ticket.fixed_by_team for ticket in tickets if ticket.category == "Other / unclear")
    top_five_share = sum(count for _, count in other_teams.most_common(5)) / 1900
    assert top_five_share >= 0.80
    assert len(other_teams) >= 5
    assert sum(ticket.csat_score is not None for ticket in tickets) == 1400
    assert round(mean(ticket.csat_score for ticket in tickets if ticket.csat_score is not None), 1) == 3.6
    csat_means = {
        arm: mean(ticket.csat_score for ticket in tickets if ticket.experiment_arm == arm and ticket.csat_score is not None)
        for arm in ("treatment", "control")
    }
    assert csat_means == {"treatment": 3.6, "control": 3.6}
    assert sum(ticket.reopened_at is not None for ticket in tickets) == 280
    assert 0.20 <= sum(ticket.parent_ticket_id is not None for ticket in tickets) / 3500 <= 0.27

    approvals = db_session.query(ApprovalRequest).all()
    vpn_count = sum(ticket.category == "VPN access" for ticket in tickets)
    assert 0.45 <= len(approvals) / vpn_count <= 0.47
    assert all(approval.status == "approved" and approval.decided_at is not None for approval in approvals)
    approval_wait_by_arm = {
        arm: [
            (approval.decided_at - approval.requested_at).total_seconds() / 3600
            for approval in approvals
            if db_session.get(Ticket, approval.ticket_id).experiment_arm == arm
        ]
        for arm in ("treatment", "control")
    }
    assert all(2.0 <= mean(waits) <= 5.0 for waits in approval_wait_by_arm.values())
    treatment_ticket = next(ticket for ticket in tickets if ticket.experiment_arm == "treatment" and ticket.approval_requested_at)
    control_ticket = next(ticket for ticket in tickets if ticket.experiment_arm == "control" and ticket.approval_requested_at)
    assert treatment_ticket.approval_requested_at == treatment_ticket.created_at
    assert control_ticket.approval_requested_at >= control_ticket.started_at


def test_seed_if_empty_is_idempotent_for_populated_database(db_session):
    """Startup seeding is safe to call repeatedly and does not overwrite existing rows."""

    assert seed_if_empty(db_session, "local-baseline-test-password", ticket_count=350)
    before = db_session.query(Ticket).count()
    assert before == 350
    assert seed_if_empty(db_session, "different-password", ticket_count=350) is False
    assert db_session.query(Ticket).count() == before