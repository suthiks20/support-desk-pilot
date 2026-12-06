"""Classifier hold-out reporting and closed-ticket deployment gate."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.classifier import load_classifier
from app.database import get_db
from app.dependencies import require_roles
from app.models import User
from app.routing import get_confidence_thresholds
from app.services.gate import evaluate_closed_ticket_gate
from app.services.thresholds import confidence_band_metrics

router = APIRouter(prefix="/analytics", tags=["analyst reporting"])


@router.get("/week6-gate")
def week6_gate(
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("analyst", "admin")),
) -> dict[str, object]:
    """Return deployment gate results measured over closed synthetic tickets."""

    artifact = load_classifier()
    if artifact is None:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Synthetic model has not been trained")
    high_threshold, _ = get_confidence_thresholds(db)
    return evaluate_closed_ticket_gate(db, high_threshold)


@router.get("/shadow-report")
def shadow_report(
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("analyst", "admin")),
) -> dict[str, object]:
    """Return hold-out precision, coverage, and the live threshold pair."""

    artifact = load_classifier()
    if artifact is None:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Synthetic model has not been trained")
    metrics = artifact["metrics"]
    high_threshold, medium_threshold = get_confidence_thresholds(db)
    if "holdout_confidences" in metrics and "holdout_correct" in metrics:
        bands = confidence_band_metrics(
            metrics["holdout_confidences"],
            metrics["holdout_correct"],
            high_threshold,
            medium_threshold,
        )
    else:
        bands = metrics["confidence_bands"]
    required_precision = {"high": 0.90, "medium": 0.75}
    report_bands: dict[str, dict[str, object]] = {}
    for band in ("high", "medium", "low"):
        band_metrics = bands[band]
        minimum = required_precision.get(band)
        precision = band_metrics["precision"] if band_metrics["count"] else None
        report_bands[band] = {
            "share": band_metrics["share"],
            "holdout_precision": precision,
            "minimum_precision": minimum,
            "passes": bool(precision is not None and minimum is not None and precision >= minimum)
            if minimum is not None else None,
        }
    return {
        "synthetic": True,
        "label": "Shadow-mode estimate on synthetic data",
        "model_version": metrics["model_version"],
        "holdout_size": metrics["holdout_size"],
        "overall_accuracy": metrics["overall_accuracy"],
        "thresholds": {
            "high": high_threshold,
            "medium": medium_threshold,
        },
        "bands": report_bands,
        "reliability": metrics["reliability"],
    }
