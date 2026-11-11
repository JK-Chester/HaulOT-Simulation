"""Streaming detection engine.

Reads telemetry events one by one, hands each to every enabled rule and collects alerts. It refuses the ground-truth
event types listed in schema.py: detections may only use what a real monitoring system could see.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Iterator
from pathlib import Path

from .rules import ALL, Rule
from .schema import GROUND_TRUTH_TYPES, epoch

DEFAULT_PROFILE = Path(__file__).with_name("baseline_profile.json")


def load_profile(path: str | Path | None = None) -> dict:
    return json.loads(Path(path or DEFAULT_PROFILE).read_text(encoding="utf-8"))


class Engine:
    def __init__(self, profile: dict, rule_ids: Iterable[str] | None = None):
        ids = list(rule_ids) if rule_ids else sorted(ALL)
        unknown = [i for i in ids if i not in ALL]
        if unknown:
            raise ValueError(f"unknown rule(s): {', '.join(unknown)}")
        self.rules: list[Rule] = [ALL[i](profile) for i in ids]

    def feed(self, event: dict) -> list[dict]:
        if event["type"] in GROUND_TRUTH_TYPES:
            raise ValueError(f"ground-truth event {event['type']!r} in the detection input; "
                             "run detections on the telemetry file, not the full event log")
        t = epoch(event["ts"])
        return [a for r in self.rules for a in r.feed(event, t)]

    def finish(self) -> list[dict]:
        return [a for r in self.rules for a in r.finish()]


def run(events: Iterable[dict], profile: dict | None = None,
        rule_ids: Iterable[str] | None = None) -> list[dict]:
    eng = Engine(profile or load_profile(), rule_ids)
    out: list[dict] = []
    for e in events:
        out += eng.feed(e)
    out += eng.finish()
    return sorted(out, key=lambda a: (a["ts"], a["rule_id"]))


def read_events(path: str | Path) -> Iterator[dict]:
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                yield json.loads(line)


def run_file(path: str | Path, profile: dict | None = None,
             rule_ids: Iterable[str] | None = None) -> list[dict]:
    return run(read_events(path), profile, rule_ids)
