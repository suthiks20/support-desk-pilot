"""Synthetic baseline seed package and compatibility exports."""

from app.experiment import stable_arm
from app.seed.baseline import TEAMS, baseline_summary, populate_database, seed_if_empty

__all__ = ["TEAMS", "baseline_summary", "populate_database", "seed_if_empty", "stable_arm"]