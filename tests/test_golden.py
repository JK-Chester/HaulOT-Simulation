"""Determinism guards. Every later phase (detections, Modbus, attacks) must keep these green."""
import hashlib

from haulsim.sim import run_scenario
from tests.conftest import FIX, SITE

# sha256 of the baseline fixture run (seed 42, 600 s) with line endings normalised.
# If this changes on purpose, regenerate it and say why in the commit message.
GOLDEN_SHA256 = "4893877787544108a9f519a505ed57c142c99d419c47f95e24e551115c7e91ea"


def _digest(path, **kw):
    out = path
    run_scenario(FIX / "scenario_baseline.yaml", out=out, stdout=False, site=SITE, seed=42, duration_s=600, **kw)
    return hashlib.sha256(out.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def test_baseline_output_matches_golden_hash(tmp_path):
    assert _digest(tmp_path / "a.jsonl") == GOLDEN_SHA256


def test_same_seed_and_different_pacing_give_identical_bytes(tmp_path):
    fast = _digest(tmp_path / "fast.jsonl", speed=0)
    paced = _digest(tmp_path / "paced.jsonl", speed=100000)  # pacing only sleeps; it must not change results
    again = _digest(tmp_path / "again.jsonl", speed=0)
    assert fast == paced == again
