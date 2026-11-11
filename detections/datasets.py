"""Labelled datasets for scoring detections.

Runs fixed-seed scenarios on the frozen fixture site and splits each run into the evidence a monitoring system could
see (`*.telemetry.jsonl`) and the answers (`*.labels.jsonl`). Also learns the baseline profile used for thresholds,
from baseline runs on seeds that are never used for scoring.
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

import yaml

from haulsim.sim import run_scenario

from .schema import GROUND_TRUTH_TYPES

ROOT = Path(__file__).resolve().parent.parent
FIX = ROOT / "tests" / "fixtures"
SITE = FIX / "site.geojson"
DURATION_S = 1800
TRAIN_SEEDS = (1001, 1002, 1003)  # learn thresholds here ...
EVAL_SEEDS = (42, 43)  # ... and score on these

# name -> (seed, scenario file or None for the baseline fixture, fault list)
DATASETS: dict[str, tuple[int, str | None, list[dict]]] = {
    "baseline": (42, None, []),
    "baseline_b": (43, None, []),
    "tower_failure": (42, "scenario_tower_failure.yaml", []),  # the fixture's own faults
    "packet_loss": (42, None, [
        {"at": 300, "type": "packet_loss", "target": "TWR-01", "value_pct": 50, "duration": 120},
        {"at": 800, "type": "packet_loss", "target": "TWR-02", "value_pct": 70, "duration": 100},
        {"at": 1300, "type": "packet_loss", "target": "TWR-03", "value_pct": 40, "duration": 120}]),
    "gate_stuck_open": (42, None, [
        {"at": 300, "type": "gate_stuck_open", "target": "GATE-01", "duration": 200},
        {"at": 900, "type": "gate_stuck_open", "target": "GATE-02", "duration": 150},
        {"at": 1400, "type": "gate_stuck_open", "target": "GATE-01", "duration": 200}]),
    "heartbeat_drop": (42, None, [
        {"at": 400, "type": "heartbeat_drop", "target": "HT-02", "duration": 90},
        {"at": 900, "type": "heartbeat_drop", "target": "HT-04", "duration": 90},
        {"at": 1400, "type": "heartbeat_drop", "target": "HT-01", "duration": 90}]),
    "crusher_full": (42, None, [
        {"at": 400, "type": "crusher_full", "target": "CRUSHER-01", "duration": 150},
        {"at": 900, "type": "crusher_full", "target": "CRUSHER-01", "duration": 150},
        {"at": 1400, "type": "crusher_full", "target": "CRUSHER-01", "duration": 150}]),
}


def _run(out: Path, seed: int, scenario: str | None, faults: list[dict]) -> None:
    sc = yaml.safe_load((FIX / (scenario or "scenario_baseline.yaml")).read_text(encoding="utf-8"))
    sc.update(seed=seed, duration_s=DURATION_S)
    if scenario is None:
        sc["faults"] = faults
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp) / "scenario.yaml"
        p.write_text(yaml.safe_dump(sc), encoding="utf-8")
        run_scenario(p, out=out, stdout=False, site=SITE)


def split(full: Path, telemetry: Path, labels: Path) -> None:
    """Write the full event log as two files: what a monitor can see, and the ground-truth answers."""
    with open(full, encoding="utf-8") as src, open(telemetry, "w", encoding="utf-8", newline="\n") as tel, \
            open(labels, "w", encoding="utf-8", newline="\n") as lab:
        for line in src:
            (lab if json.loads(line)["type"] in GROUND_TRUTH_TYPES else tel).write(line)


def build(out_dir: str | Path) -> dict[str, Path]:
    """Generate every dataset into out_dir; returns name -> telemetry path (labels sit beside it)."""
    out_dir = Path(out_dir)
    (out_dir / "train").mkdir(parents=True, exist_ok=True)
    paths = {}
    for name, (seed, scenario, faults) in DATASETS.items():
        full = out_dir / f"{name}.full.jsonl"
        _run(full, seed, scenario, faults)
        split(full, out_dir / f"{name}.telemetry.jsonl", out_dir / f"{name}.labels.jsonl")
        full.unlink()
        paths[name] = out_dir / f"{name}.telemetry.jsonl"
    for seed in TRAIN_SEEDS:
        full = out_dir / "train" / f"baseline_{seed}.full.jsonl"
        _run(full, seed, None, [])
        split(full, out_dir / "train" / f"baseline_{seed}.telemetry.jsonl", out_dir / "train" / f"baseline_{seed}.labels.jsonl")
        full.unlink()
    return paths


def learn_profile(train_dir: str | Path) -> dict:
    """Thresholds from the baseline-train runs only: per-tower maxima and the longest open-with-no-vehicle gate run."""
    towers: dict[str, dict] = {}
    gate_run = 0
    for p in sorted(Path(train_dir).glob("baseline_*.telemetry.jsonl")):
        runs: dict[str, int] = {}
        for e in map(json.loads, p.read_text(encoding="utf-8").splitlines()):
            if e["type"] != "device_snapshot":
                continue
            d, src = e["data"], e["source"]
            if src.startswith("TWR-"):
                t = towers.setdefault(src, {"latency_max": 0.0, "loss_max": 0.0})
                t["latency_max"] = max(t["latency_max"], d["latency_ms"])
                t["loss_max"] = max(t["loss_max"], d["packet_loss_pct"])
            elif src.startswith("GATE-"):
                idle_open = d["position_pct"] >= 100 and d["vehicle_present"] == 0
                runs[src] = runs.get(src, 0) + 1 if idle_open else 0
                gate_run = max(gate_run, runs[src])
    return {"train_seeds": list(TRAIN_SEEDS), "towers": towers, "gate_open_empty_max_snapshots": gate_run}
