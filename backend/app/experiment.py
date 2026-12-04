"""Stable employee-level assignment for the 80/20 pilot."""

import hashlib


def stable_arm(employee_id: str) -> str:
    """Assign an employee to treatment (80%) or control (20%) deterministically."""

    bucket = int(hashlib.sha256(employee_id.encode()).hexdigest()[:8], 16) % 100
    return "treatment" if bucket < 80 else "control"