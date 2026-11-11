"""Shared constants: which event types are ground truth and must never reach a detection."""

from __future__ import annotations

from datetime import datetime

# Written by the simulator only so that results can be scored. A real monitoring system never sees them.
GROUND_TRUTH_TYPES = frozenset({"fault_injected", "fault_cleared"})


def epoch(ts: str) -> float:
    """ISO 8601 simulated time (e.g. 2026-01-01T00:10:10.000Z) to seconds."""
    return datetime.fromisoformat(ts).timestamp()
