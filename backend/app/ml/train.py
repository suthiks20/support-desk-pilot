"""Stratified hold-out training and calibration for synthetic team routing."""

from collections import Counter
from pathlib import Path
from typing import Any

import joblib
from sklearn.calibration import CalibratedClassifierCV
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sqlalchemy.orm import Session

from app.constants import HIGH_CONFIDENCE, MEDIUM_CONFIDENCE
from app.ml.text import build_routing_text
from app.models import Ticket

MODEL_VERSION = "synthetic-tfidf-logreg-calibrated-v2"
MODEL_PATH = Path(__file__).resolve().parents[2] / "artifacts" / "team_classifier.joblib"


def _band(confidence: float) -> str:
    """Map a calibrated probability to the configured confidence band."""

    if confidence >= HIGH_CONFIDENCE:
        return "high"
    if confidence >= MEDIUM_CONFIDENCE:
        return "medium"
    return "low"


def _reliability_table(confidences: list[float], correct: list[bool], bins: int = 10) -> list[dict[str, float | int]]:
    """Return equal-width confidence bins using hold-out predictions only."""

    table: list[dict[str, float | int]] = []
    for index in range(bins):
        lower = index / bins
        upper = (index + 1) / bins
        members = [
            position
            for position, confidence in enumerate(confidences)
            if lower <= confidence < upper or (index == bins - 1 and confidence == 1.0)
        ]
        table.append(
            {
                "lower": round(lower, 2),
                "upper": round(upper, 2),
                "count": len(members),
                "mean_confidence": round(sum(confidences[position] for position in members) / len(members), 4) if members else 0.0,
                "accuracy": round(sum(correct[position] for position in members) / len(members), 4) if members else 0.0,
            }
        )
    return table


def train_model(
    examples: list[tuple[str, str]],
    model_path: Path = MODEL_PATH,
    seed: int = 20261204,
) -> dict[str, Any]:
    """Fit on a stratified 70% split and evaluate calibration on the held-out 30%."""

    if len(examples) < 70:
        raise ValueError("At least 70 labeled synthetic examples are required")
    texts = [text for text, _ in examples]
    labels = [label for _, label in examples]
    label_counts = Counter(labels)
    if len(label_counts) < 2 or min(label_counts.values()) < 4:
        raise ValueError("Each team needs at least four labeled examples for stratified calibration")
    train_texts, test_texts, train_labels, test_labels = train_test_split(
        texts,
        labels,
        test_size=0.30,
        random_state=seed,
        stratify=labels,
    )
    calibrated = CalibratedClassifierCV(
        estimator=LogisticRegression(max_iter=1000, random_state=seed),
        method="sigmoid",
        cv=3,
    )
    pipeline = Pipeline(
        [
            ("tfidf", TfidfVectorizer(ngram_range=(1, 2), max_features=8000, min_df=1)),
            ("calibrated", calibrated),
        ]
    )
    pipeline.fit(train_texts, train_labels)
    probabilities = pipeline.predict_proba(test_texts)
    classifier = pipeline.named_steps["calibrated"]
    predictions: list[str] = []
    confidences: list[float] = []
    correct: list[bool] = []
    for truth, row in zip(test_labels, probabilities, strict=True):
        best_index = int(row.argmax())
        prediction = str(classifier.classes_[best_index])
        confidence = float(row[best_index])
        predictions.append(prediction)
        confidences.append(confidence)
        correct.append(prediction == truth)

    threshold_sweep_rows = threshold_sweep(confidences, correct)
    chosen_high_threshold = choose_high_threshold(threshold_sweep_rows)
    break_even = 0.70

    band_metrics: dict[str, dict[str, float | int]] = {}
    for name in ("high", "medium", "low"):
        if name == "high":
            indexes = [index for index, value in enumerate(confidences) if value >= chosen_high_threshold]
        elif name == "medium":
            indexes = [index for index, value in enumerate(confidences) if break_even <= value < chosen_high_threshold]
        else:
            indexes = [index for index, value in enumerate(confidences) if value < break_even]
        band_metrics[name] = {
            "count": len(indexes),
            "share": round(len(indexes) / len(test_labels), 4),
            "precision": round(sum(correct[index] for index in indexes) / len(indexes), 4) if indexes else 0.0,
            "coverage": round(len(indexes) / len(test_labels), 4),
        }
    metrics = {
        "synthetic": True,
        "label": "Shadow-mode estimate on synthetic data",
        "model_version": MODEL_VERSION,
        "train_size": len(train_texts),
        "holdout_size": len(test_texts),
        "overall_accuracy": round(sum(correct) / len(correct), 4),
        "thresholds": {"high": chosen_high_threshold, "medium": break_even},
        "threshold_sweep": threshold_sweep_rows,
        "confidence_bands": band_metrics,
        "reliability": _reliability_table(confidences, correct),
    }
    artifact = {"model": pipeline, "version": MODEL_VERSION, "metrics": metrics}
    model_path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(artifact, model_path)
    return artifact


def threshold_sweep(
    confidences: list[float],
    correct: list[bool],
) -> list[dict[str, float | int]]:
    """Return coverage and precision for thresholds 0.50 through 0.95."""

    rows: list[dict[str, float | int]] = []
    for step in range(50, 100, 5):
        threshold = step / 100
        indexes = [index for index, confidence in enumerate(confidences) if confidence >= threshold]
        coverage = len(indexes) / len(confidences) if confidences else 0.0
        precision = sum(correct[index] for index in indexes) / len(indexes) if indexes else 0.0
        rows.append(
            {
                "threshold": round(threshold, 2),
                "coverage": round(coverage, 4),
                "precision": round(precision, 4),
            }
        )
    return rows


def choose_high_threshold(sweep: list[dict[str, float | int]]) -> float:
    """Choose the lowest threshold meeting precision and coverage gates."""

    eligible = [
        row
        for row in sorted(sweep, key=lambda item: float(item["threshold"]))
        if float(row["threshold"]) >= 0.75
    ]
    for row in eligible:
        if float(row["precision"]) >= 0.90 and float(row["coverage"]) >= 0.30:
            return float(row["threshold"])
    return 0.95


def train_classifier(db: Session) -> int:
    """Train on synthetic closed tickets with a single shared masked-text builder."""

    tickets = (
        db.query(Ticket)
        .filter(
            Ticket.synthetic.is_(True),
            Ticket.status == "closed",
        )
        .all()
    )
    examples: list[tuple[str, str]] = []
    for ticket in tickets:
        label = ticket.fixed_by_team or ticket.closing_team
        if label is None:
            continue
        examples.append(
            (
                build_routing_text(
                    ticket.category,
                    ticket.title,
                    ticket.need_answer,
                    ticket.affected_answer,
                    ticket.blocked_answer,
                    ticket.description,
                ),
                label,
            )
        )
    if len(examples) < 70:
        return 0
    train_model(examples)
    return len(examples)