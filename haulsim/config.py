"""Scenario loading. Every tunable lives on Scenario so a YAML file can override it."""

from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field

from .models import Fault, Zone


class Scenario(BaseModel):
    model_config = ConfigDict(extra="forbid")
    seed: int = 42
    duration_s: float = Field(default=1800, gt=0)
    speed: float = Field(default=0, ge=0)  # sim seconds per real second; 0 = unthrottled
    trucks: int = Field(default=4, ge=1, le=9)
    site: str = "site.geojson"  # relative to the scenario file
    output: str = "out/events.jsonl"
    start_time: str = "2026-01-01T00:00:00+00:00"
    tick_s: float = Field(default=1.0, gt=0)
    telemetry_interval_s: float = Field(default=1.0, gt=0)
    snapshot_interval_s: float = Field(default=10.0, gt=0)
    # trucks
    heartbeat_timeout_s: float = 10.0
    min_gap_m: float = 25.0       # standstill gap to the truck ahead (centre to centre), also the base of the following distance
    headway_s: float = 4.0        # time gap: following distance is min_gap_m + speed * headway_s
    queue_gap_m: float = 60.0     # spacing of trucks waiting for a busy bay
    payload_t: float = 200.0
    load_time_s: float = 90.0
    dump_time_s: float = 40.0
    loaded_factor: float = 0.75
    dispatch_stagger_s: float = 30.0
    # devices
    tower_range_m: float = 1000.0
    latency_limit_ms: float = 500.0  # heartbeat acks slower than this count as lost
    gate_transition_s: float = 4.0
    gate_hold_open_s: float = 10.0
    crusher_capacity_t: float = 600.0
    crusher_tph: float = 1800.0
    crusher_high_level_pct: float = 85.0
    # scenario content
    exclusion_zones: list[Zone] = []
    faults: list[Fault] = []
    attacks: list[Fault] = []  # same shape as faults; labelled attack_injected / attack_cleared

    _path: Path | None = None

    def site_path(self) -> Path:
        base = self._path.parent if self._path else Path.cwd()
        return base / self.site


def load_scenario(path: str | Path) -> Scenario:
    path = Path(path)
    sc = Scenario.model_validate(yaml.safe_load(path.read_text()) or {})
    sc._path = path
    for i, f in enumerate(sc.faults, 1):
        f.id = f"F{i:02d}"
    for i, a in enumerate(sc.attacks, 1):
        a.id = f"A{i:02d}"
    return sc
