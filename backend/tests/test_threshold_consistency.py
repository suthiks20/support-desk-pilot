"""Regression tests for shared routing-threshold defaults."""

import asyncio
from types import SimpleNamespace

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import classifier, main
from app.classifier import MODEL_VERSION
from app.models import RoutingSettings
from app.routing import get_confidence_thresholds
from app.routes.analytics_classifier import shadow_report
from app.services.thresholds import choose_high_threshold, derive_break_even


def _artifact():
    """Return a small deterministic hold-out artifact for threshold tests."""

    sweep = [
        {"threshold": 0.75, "coverage": 0.48, "precision": 0.95},
        {"threshold": 0.80, "coverage": 0.36, "precision": 0.96},
        {"threshold": 0.85, "coverage": 0.31, "precision": 0.98},
    ]
    return {
        "version": MODEL_VERSION,
        "metrics": {
            "threshold_sweep": sweep,
            "thresholds": {"high": 0.80, "medium": 0.70},
            "holdout_size": 4,
            "overall_accuracy": 0.75,
            "holdout_confidences": [0.95, 0.82, 0.72, 0.65],
            "holdout_correct": [True, True, False, True],
            "confidence_bands": {},
            "reliability": [],
            "model_version": MODEL_VERSION,
        },
    }


def test_break_even_and_high_threshold_selection():
    """Use break-even directly and select qualifying coverage nearest 35%."""

    assert derive_break_even(0.76, 1, 10) == 0.66
    assert derive_break_even(0.85, 1, 10) == 0.75
    assert choose_high_threshold(_artifact()["metrics"]["threshold_sweep"]) == 0.8


def test_missing_settings_fallback_uses_artifact_threshold_without_floor(db_session, monkeypatch):
    """A missing row does not silently raise the artifact's medium threshold."""

    monkeypatch.setattr(classifier, "load_classifier", _artifact)
    assert get_confidence_thresholds(db_session) == (0.8, 0.7)


def test_fresh_app_startup_keeps_artifact_live_and_shadow_thresholds_equal(monkeypatch):
    """Startup creates default settings aligned with training and shadow reporting."""

    engine = create_engine("sqlite://")
    session_factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    artifact = _artifact()
    monkeypatch.setattr(main, "engine", engine)
    monkeypatch.setattr(main, "SessionLocal", session_factory)
    monkeypatch.setattr(
        main,
        "get_settings",
        lambda: SimpleNamespace(auto_seed=False, demo_password=None),
    )
    monkeypatch.setattr(classifier, "load_classifier", lambda: artifact)

    async def start_application():
        async with main.lifespan(main.app):
            with session_factory() as db:
                settings = db.get(RoutingSettings, 1)
                assert settings is not None
                assert (settings.p_h, settings.t_hours, settings.d_hours) == (0.80, 1.0, 10.0)
                assert (settings.high_threshold, settings.medium_threshold) == (0.8, 0.7)
                live_thresholds = get_confidence_thresholds(db)
                shadow_thresholds = shadow_report(db=db, _=None)["thresholds"]
                assert live_thresholds == (artifact["metrics"]["thresholds"]["high"], artifact["metrics"]["thresholds"]["medium"])
                assert shadow_thresholds == {"high": live_thresholds[0], "medium": live_thresholds[1]}

    asyncio.run(start_application())
    engine.dispose()
