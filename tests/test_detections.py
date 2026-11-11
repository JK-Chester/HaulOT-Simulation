"""Detections: each rule fires on its scenario, stays silent on the baseline, and never sees ground truth."""
import json
import re
from pathlib import Path

import pytest

from detections import datasets
from detections.engine import Engine, load_profile, run, run_file
from detections.rules import ALL
from haulsim.__main__ import main

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def ds(tmp_path_factory):
    d = tmp_path_factory.mktemp("datasets")
    datasets.build(d)
    return d


def rules_fired(ds, name):
    return {a["rule_id"] for a in run_file(ds / f"{name}.telemetry.jsonl")}


def test_baselines_raise_no_alerts(ds):
    for name in ("baseline", "baseline_b", "baseline_modbus"):
        assert run_file(ds / f"{name}.telemetry.jsonl") == []


@pytest.mark.parametrize("name,expected", [
    ("tower_failure", {"R01", "R02", "R04", "R05", "R07"}),
    ("packet_loss", {"R04"}),
    ("gate_stuck_open", {"R05"}),
    ("heartbeat_drop", {"R03"}),
    ("crusher_full", {"R06"}),
])
def test_each_fault_is_detected(ds, name, expected):
    assert expected <= rules_fired(ds, name)


@pytest.mark.parametrize("name,expected", [
    ("gate_hold_open", {"R08"}),
    ("crusher_stop", {"R08"}),
    ("setpoint_tamper", {"R08"}),
    ("command_replay", {"R08"}),
    ("telemetry_spoof", {"R09"}),
])
def test_each_attack_is_detected(ds, name, expected):
    assert expected <= rules_fired(ds, name)


def test_false_dump_permit_is_a_known_undetected_gap(ds):
    # documented in detection_results.md, not an oversight: the permit is read-only and nothing cross-checks it
    assert rules_fired(ds, "false_dump_permit") == set()


FAULT_AND_ATTACK_DATASETS = ("tower_failure", "packet_loss", "gate_stuck_open", "heartbeat_drop", "crusher_full",
                            "gate_hold_open", "crusher_stop", "setpoint_tamper", "command_replay", "telemetry_spoof")


def test_every_rule_is_exercised(ds):
    fired = set().union(*(rules_fired(ds, n) for n in FAULT_AND_ATTACK_DATASETS))
    assert fired == set(ALL)


def test_profile_is_reproducible_from_the_train_seeds(ds):
    assert datasets.learn_profile(ds / "train") == load_profile()


def test_engine_refuses_ground_truth():
    with pytest.raises(ValueError, match="ground-truth"):
        Engine(load_profile()).feed({"ts": "2026-01-01T00:00:00.000Z", "type": "fault_injected",
                                     "source": "TWR-01", "data": {}})


def test_detection_code_never_touches_labels():
    # only the scorer, the dataset splitter and the shared schema may mention ground truth
    allowed = {"evaluate.py", "datasets.py", "schema.py"}
    for p in (ROOT / "detections").rglob("*.py"):
        if p.name in allowed:
            continue
        text = p.read_text(encoding="utf-8")
        assert not re.search(r"fault_injected|fault_cleared|attack_injected|attack_cleared|\.labels", text), p


def test_run_file_opens_only_the_telemetry_file(ds, monkeypatch):
    opened = []
    real = open

    def spy(f, *a, **k):
        opened.append(str(f))
        return real(f, *a, **k)
    monkeypatch.setattr("builtins.open", spy)
    run_file(ds / "tower_failure.telemetry.jsonl")
    assert not [o for o in opened if "labels" in o]


def _gate(ts, pos, cmd=0, veh=0, state="open", code=0):
    return {"ts": f"2026-01-01T00:{ts // 60:02d}:{ts % 60:02d}.000Z", "type": "device_snapshot", "source": "GATE-01",
            "data": {"state": state, "position_pct": pos, "cmd_open": cmd, "vehicle_present": veh, "fault_code": code}}


def test_r05_behavioural_checks_work_without_a_fault_report():
    # a gate that never reports a fault: held open with no vehicle, then commanded open but stuck closed
    held_open = [_gate(i * 10, 100) for i in range(10)]
    assert {a["evidence"]["basis"] for a in run(held_open, rule_ids=["R05"])} == {"behaviour"}
    stuck_closed = [_gate(i * 10, 0, cmd=1, state="closed") for i in range(4)]
    assert {a["evidence"]["basis"] for a in run(stuck_closed, rule_ids=["R05"])} == {"behaviour"}
    normal = [_gate(0, 100, veh=1), _gate(10, 100, veh=0), _gate(20, 0, state="closed")]
    assert run(normal, rule_ids=["R05"]) == []


def test_detect_cli_prints_alerts_and_rejects_the_full_log(ds, capsys, tmp_path):
    assert main(["detect", str(ds / "packet_loss.telemetry.jsonl"), "--rules", "R04"]) == 0
    out = capsys.readouterr().out.strip().splitlines()
    assert out and all(json.loads(line)["rule_id"] == "R04" for line in out)
    mixed = tmp_path / "mixed.jsonl"
    mixed.write_text(json.dumps({"ts": "2026-01-01T00:00:00.000Z", "type": "fault_injected", "source": "TWR-01",
                                 "data": {}}) + "\n")
    assert main(["detect", str(mixed)]) == 1
