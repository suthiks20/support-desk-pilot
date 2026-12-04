"""Tests for deterministic synthetic language and held-out calibrated model metrics."""

from collections import Counter

from app.ml.synthetic_text import OTHER_TEAM_WEIGHTS, TEAM_TEMPLATES, TEAMS, VAGUE_PHRASES, generate_labeled_examples
from app.ml.text import build_routing_text
from app.ml.train import train_model
from app.routing import route_ticket


def test_synthetic_text_has_required_templates_noise_and_other_spread():
    """Generated examples are reproducible, noisy, and span five-plus Other teams."""

    first = generate_labeled_examples(2000, seed=77)
    second = generate_labeled_examples(2000, seed=77)
    assert first == second
    assert all(len(TEAM_TEMPLATES[team]) >= 12 for team in TEAMS)
    vague_share = sum(need in VAGUE_PHRASES for _, _, _, need, _, _ in first) / len(first)
    assert 0.20 <= vague_share <= 0.30
    other_counts = Counter(team for category, team, *_ in first if category == "Other / unclear")
    assert sum(other_counts[team] for team in TEAMS[:5]) / sum(other_counts.values()) >= 0.80
    assert len([team for team in TEAMS if other_counts[team]]) >= 5
    assert sum(OTHER_TEAM_WEIGHTS[:5]) >= 0.80


def test_calibrated_holdout_has_medium_coverage_and_handles_unseen_text(tmp_path):
    """The 30% hold-out is scored separately and unseen short text is routable."""

    rows = generate_labeled_examples(2400, seed=20261204)
    examples = [
        (build_routing_text(category, title, need, affected, "yes", description), team)
        for category, team, title, need, affected, description in rows
    ]
    artifact = train_model(examples, tmp_path / "classifier.joblib")
    metrics = artifact["metrics"]
    assert metrics["train_size"] == 1680
    assert metrics["holdout_size"] == 720
    assert 0.65 <= metrics["overall_accuracy"] <= 0.75
    assert metrics["confidence_bands"]["medium"]["count"] > 0
    assert len(metrics["reliability"]) == 10

    unseen = build_routing_text("Other / unclear", "Travel claim rejected", None, None, None, "travel claim rejected")
    probabilities = artifact["model"].predict_proba([unseen])[0]
    predicted_team = artifact["model"].classes_[int(probabilities.argmax())]
    confidence = float(probabilities.max())
    assert predicted_team in TEAMS
    assert 0.0 <= confidence <= 1.0
    assert predicted_team == "Finance Apps"


def test_shadow_mode_records_prediction_but_keeps_treatment_in_triage(monkeypatch):
    """Shadow mode never turns a classifier suggestion into an automatic assignment."""

    monkeypatch.setattr("app.routing.predict_team", lambda _: ("Finance Apps", 0.98, "test-model"))
    result = route_ticket(
        "Other / unclear",
        "A supported synthetic request.",
        "treatment",
        high_threshold=0.90,
        medium_threshold=0.75,
        shadow_mode=True,
    )
    assert result.assigned_team == "Human Triage"
    assert result.suggested_team == "Finance Apps"
    assert result.confidence == 0.98
    assert result.decision_type == "shadow_mode_triage"