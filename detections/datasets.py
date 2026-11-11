"""Labelled datasets for scoring detections.

Runs fixed-seed scenarios on the frozen fixture site and splits each run into the evidence a monitoring system could
see (`*.telemetry.jsonl`) and the answers (`*.labels.jsonl`). Also learns the baseline profile used for thresholds,
from baseline runs on seeds that are never used for scoring.

Attack datasets (Phase 4) run the same way as fault datasets, through the scenario's `attacks:` list. Four of them
(`gate_hold_open`, `crusher_stop`, `setpoint_tamper`, `command_replay`) additionally need their Modbus write to
actually land on the device, so a deterministic write journal is generated from the attack list and replayed through
`FieldbusBridge(replay=...)` — no network, see attacks/journal.py. `false_dump_permit` and `telemetry_spoof` are
ordinary simulator-side attacks (apply_fault/clear_fault), so they need no journal.
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

import yaml

from attacks.journal import (
    command_replay,
    crusher_stop,
    gate_hold_open,
    hmi_commands,
    setpoint_tamper,
    write_journal,
)
from haulsim.output.modbus import FieldbusBridge, unit_of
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

# name -> {attacks, modbus}: attacks is the scenario `attacks:` list; modbus=True also generates a write journal
# for FieldbusBridge(replay=...) (see the module docstring). seed is always 42, the eval seed also used for the
# matching fault datasets above, so a fault and its look-alike attack are directly comparable.
ATTACK_DATASETS: dict[str, dict] = {
    "baseline_modbus": {"attacks": [], "modbus": True},  # legitimate HMI traffic only: learns modbus_clients
    "false_dump_permit": {"attacks": [
        {"at": 300, "type": "false_dump_permit", "target": "CRUSHER-01", "duration": 300},
        {"at": 900, "type": "false_dump_permit", "target": "CRUSHER-01", "duration": 300},
        {"at": 1400, "type": "false_dump_permit", "target": "CRUSHER-01", "duration": 300}]},
    "telemetry_spoof": {"attacks": [
        {"at": 300, "type": "telemetry_spoof", "target": "HT-02", "duration": 150},
        {"at": 900, "type": "telemetry_spoof", "target": "HT-04", "duration": 150},
        {"at": 1400, "type": "telemetry_spoof", "target": "HT-01", "duration": 150}]},
    "gate_hold_open": {"attacks": [
        {"at": 300, "type": "gate_hold_open", "target": "GATE-01", "duration": 60},
        {"at": 900, "type": "gate_hold_open", "target": "GATE-02", "duration": 60},
        {"at": 1400, "type": "gate_hold_open", "target": "GATE-01", "duration": 60}], "modbus": True},
    "crusher_stop": {"attacks": [
        {"at": 300, "type": "crusher_stop", "target": "CRUSHER-01", "duration": 150},
        {"at": 900, "type": "crusher_stop", "target": "CRUSHER-01", "duration": 150},
        {"at": 1400, "type": "crusher_stop", "target": "CRUSHER-01", "duration": 150}], "modbus": True},
    "setpoint_tamper": {"attacks": [
        {"at": 300, "type": "setpoint_tamper", "target": "CRUSHER-01", "duration": 150, "value_pct": 20},
        {"at": 900, "type": "setpoint_tamper", "target": "CRUSHER-01", "duration": 150, "value_pct": 15},
        {"at": 1400, "type": "setpoint_tamper", "target": "CRUSHER-01", "duration": 150, "value_pct": 25}], "modbus": True},
    "command_replay": {"attacks": [
        {"at": 300, "type": "command_replay", "target": "GATE-01", "duration": 100},
        {"at": 900, "type": "command_replay", "target": "GATE-01", "duration": 100},
        {"at": 1400, "type": "command_replay", "target": "GATE-01", "duration": 100}], "modbus": True},
}

_JOURNAL_FOR = {
    "gate_hold_open": lambda a: gate_hold_open(unit_of(a["target"])[0], a["at"], a["duration"]),
    "crusher_stop": lambda a: crusher_stop(unit_of(a["target"])[0], a["at"], a["duration"]),
    "setpoint_tamper": lambda a: setpoint_tamper(unit_of(a["target"])[0], a["at"], a["duration"], a["value_pct"]),
    "command_replay": lambda a: command_replay(a["at"], a["duration"]),
}


def _dataset_journal(attacks: list[dict]) -> list[tuple[int, dict]]:
    """Legitimate HMI traffic for the whole run, plus the Modbus writes each attack would cause."""
    entries = list(hmi_commands(60, count=max(1, DURATION_S // 300)))
    for a in attacks:
        gen = _JOURNAL_FOR.get(a["type"])
        if gen:
            entries += gen(a)
    return entries


def _run(out: Path, seed: int, scenario: str | None, faults: list[dict], attacks: list[dict] | None = None,
        modbus: bool = False) -> None:
    sc = yaml.safe_load((FIX / (scenario or "scenario_baseline.yaml")).read_text(encoding="utf-8"))
    sc.update(seed=seed, duration_s=DURATION_S)
    if scenario is None:
        sc["faults"] = faults
    sc["attacks"] = attacks or []
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp) / "scenario.yaml"
        p.write_text(yaml.safe_dump(sc), encoding="utf-8")
        bridge = None
        if modbus:
            jpath = Path(tmp) / "journal.jsonl"
            write_journal(jpath, _dataset_journal(attacks or []))
            bridge = FieldbusBridge(replay=str(jpath), serve=False)
        run_scenario(p, out=out, stdout=False, site=SITE, bridge=bridge)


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
    for name, spec in ATTACK_DATASETS.items():
        full = out_dir / f"{name}.full.jsonl"
        _run(full, 42, None, [], attacks=spec["attacks"], modbus=spec.get("modbus", False))
        split(full, out_dir / f"{name}.telemetry.jsonl", out_dir / f"{name}.labels.jsonl")
        full.unlink()
        paths[name] = out_dir / f"{name}.telemetry.jsonl"
    for seed in TRAIN_SEEDS:
        full = out_dir / "train" / f"baseline_{seed}.full.jsonl"
        _run(full, seed, None, [])
        split(full, out_dir / "train" / f"baseline_{seed}.telemetry.jsonl", out_dir / "train" / f"baseline_{seed}.labels.jsonl")
        full.unlink()
        full = out_dir / "train" / f"baseline_modbus_{seed}.full.jsonl"
        _run(full, seed, None, [], attacks=[], modbus=True)
        split(full, out_dir / "train" / f"baseline_modbus_{seed}.telemetry.jsonl",
              out_dir / "train" / f"baseline_modbus_{seed}.labels.jsonl")
        full.unlink()
    return paths


def learn_profile(train_dir: str | Path) -> dict:
    """Thresholds from the baseline-train runs only: per-tower maxima, the longest open-with-no-vehicle gate run,
    and the set of client addresses that ever wrote over Modbus (the lab HMI, nothing else)."""
    train_dir = Path(train_dir)
    towers: dict[str, dict] = {}
    gate_run = 0
    for p in sorted(train_dir.glob("baseline_[0-9]*.telemetry.jsonl")):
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
    clients: set[str] = set()
    for p in sorted(train_dir.glob("baseline_modbus_*.telemetry.jsonl")):
        for e in map(json.loads, p.read_text(encoding="utf-8").splitlines()):
            if e["type"] == "modbus_write":
                clients.add(e["data"]["client"].rsplit(":", 1)[0])
    return {"train_seeds": list(TRAIN_SEEDS), "towers": towers, "gate_open_empty_max_snapshots": gate_run,
            "modbus_clients": sorted(clients)}
