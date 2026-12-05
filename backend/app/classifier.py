"""Compatibility facade for the calibrated synthetic team classifier."""

from functools import lru_cache
from typing import Any

import joblib
from sqlalchemy.orm import Session

from app.ml.synthetic_text import generate_labeled_examples
from app.ml.text import build_routing_text, mask_sensitive_text
from app.ml.train import MODEL_PATH, MODEL_VERSION, train_classifier as _train_classifier, train_model


def train_classifier(db: Session) -> int:
    """Train on a stratified hold-out workflow and clear any cached artifact."""

    trained_count = _train_classifier(db)
    if trained_count:
        load_classifier.cache_clear()
    return trained_count


@lru_cache(maxsize=1)
def load_classifier() -> dict[str, Any] | None:
    """Load persisted model and hold-out metrics if the seed command trained one."""

    if not MODEL_PATH.exists():
        return None
    return joblib.load(MODEL_PATH)


def train_synthetic_classifier() -> int:
    """Train a hold-out-calibrated classifier when no baseline rows are available."""

    examples = []
    for category, team, title, need, affected, description in generate_labeled_examples(3500):
        examples.append(
            (
                build_routing_text(category, title, need, affected, None, description),
                team,
            )
        )
    train_model(examples)
    load_classifier.cache_clear()
    return len(examples)


def predict_team(text: str) -> tuple[str, float, str] | None:
    """Return predicted team, calibrated maximum probability, and version."""

    artifact = load_classifier()
    if artifact is None:
        return None
    model = artifact["model"]
    probabilities = model.predict_proba([text])[0]
    best_index = int(probabilities.argmax())
    return str(model.classes_[best_index]), float(probabilities[best_index]), str(artifact["version"])


def predict_top_teams(text: str, limit: int = 3) -> list[tuple[str, float]]:
    """Return up to three calibrated team suggestions ordered by confidence."""

    artifact = load_classifier()
    if artifact is None:
        return []
    model = artifact["model"]
    probabilities = model.predict_proba([text])[0]
    order = probabilities.argsort()[::-1][:limit]
    return [(str(model.classes_[index]), float(probabilities[index])) for index in order]


__all__ = [
    "MODEL_PATH",
    "MODEL_VERSION",
    "build_routing_text",
    "load_classifier",
    "mask_sensitive_text",
    "predict_team",
    "predict_top_teams",
    "train_classifier",
    "train_synthetic_classifier",
]