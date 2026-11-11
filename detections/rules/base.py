from __future__ import annotations

from datetime import UTC, datetime


def iso(t: float) -> str:
    return datetime.fromtimestamp(t, UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


class Rule:
    """One detection. Subclasses set id/severity and implement feed(); finish() flushes pending decisions."""

    id = ""
    severity = "medium"

    def __init__(self, profile: dict):
        self.profile = profile

    def alert(self, t: float, source: str, summary: str, **evidence) -> dict:
        return {"ts": iso(t), "rule_id": self.id, "severity": self.severity, "source": source,
                "summary": summary, "evidence": evidence}

    def feed(self, event: dict, t: float) -> list[dict]:
        return []

    def finish(self) -> list[dict]:
        return []
