"""Synthetic-only TF-IDF and logistic-regression team classifier."""

import re
from functools import lru_cache
from pathlib import Path
from typing import Any

import joblib
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sqlalchemy.orm import Session

from app.models import Ticket

MODEL_VERSION = "synthetic-tfidf-logreg-v1"
MODEL_PATH = Path(__file__).resolve().parents[1] / "artifacts" / "team_classifier.joblib"


def mask_sensitive_text(text: str) -> str:
    """Mask common email, phone, employee-ID, and explicitly named-person patterns."""

    masked = re.sub(r"\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b", "[EMAIL]", text)
    masked = re.sub(r"\b(?:\+?\d[\d ()-]{7,}\d)\b", "[PHONE]", masked)
    masked = re.sub(r"\b(?:SYN-EMP|RESOLVER)-[A-Z0-9_-]+\b", "[ID]", masked, flags=re.IGNORECASE)
    masked = re.sub(r"\b[A-Z]{2,8}[-_]\d{3,}\b", "[ID]", masked)
    return re.sub(
        r"\b(?:my name is|employee is|user is|I am|I'm)\s+[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?",
        "[PERSON]",
        masked,
        flags=re.IGNORECASE,
    )


def train_classifier(db: Session) -> int:
    """Train and persist a team classifier using only synthetic closed tickets."""

    examples = (
        db.query(Ticket.description, Ticket.closing_team)
        .filter(Ticket.synthetic.is_(True), Ticket.closing_team.is_not(None))
        .all()
    )
    if len(examples) < 14 or len({team for _, team in examples}) < 2:
        return 0
    texts = [mask_sensitive_text(description) for description, _ in examples]
    labels = [team for _, team in examples]
    pipeline = Pipeline(
        [
            ("tfidf", TfidfVectorizer(ngram_range=(1, 2), max_features=5000)),
            ("classifier", LogisticRegression(max_iter=1000, random_state=17)),
        ]
    )
    pipeline.fit(texts, labels)
    MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump({"model": pipeline, "version": MODEL_VERSION}, MODEL_PATH)
    load_classifier.cache_clear()
    return len(examples)


@lru_cache(maxsize=1)
def load_classifier() -> dict[str, Any] | None:
    """Load the local synthetic model if the seed command has trained one."""

    if not MODEL_PATH.exists():
        return None
    return joblib.load(MODEL_PATH)


def predict_team(text: str) -> tuple[str, float, str] | None:
    """Return the predicted team, maximum class probability, and model version."""

    artifact = load_classifier()
    if artifact is None:
        return None
    model = artifact["model"]
    probabilities = model.predict_proba([mask_sensitive_text(text)])[0]
    best_index = int(probabilities.argmax())
    return str(model.classes_[best_index]), float(probabilities[best_index]), str(artifact["version"])