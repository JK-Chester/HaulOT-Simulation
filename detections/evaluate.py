"""Score the rules against ground truth. The only module (with the dataset splitter) that reads the labels files.

An alert counts as a true positive if it falls inside a fault or attack window (start to end plus a 60 s grace for
effects that outlast it). Any other alert is a false positive. A fault or attack is detected if any rule alerts
inside its window; time-to-detect is the first such alert minus its start.
"""

from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path

from .datasets import EVAL_SEEDS, TRAIN_SEEDS
from .engine import load_profile, run_file
from .rules import ALL
from .schema import epoch

GRACE_S = 60.0
# (fault dataset, attack dataset, the symptom they share). See docs/security/phase4_design_note.md section 5.
PAIRS = [("gate_stuck_open", "gate_hold_open", "the gate is open with no vehicle present"),
        ("crusher_full", "crusher_stop", "the crusher stops accepting dumps, so trucks queue")]


def _windows(labels: Path) -> list[dict]:
    open_, out = {}, []
    for e in map(json.loads, labels.read_text(encoding="utf-8").splitlines()):
        d, kind = e["data"], "attack" if "attack_id" in e["data"] or e["type"].startswith("attack_") else "fault"
        idk, tk = ("attack_id", "attack_type") if kind == "attack" else ("fault_id", "fault_type")
        if e["type"] in ("fault_injected", "attack_injected"):
            open_[d[idk]] = {"id": d[idk], "type": d[tk], "target": d["target"], "kind": kind,
                             "start": epoch(e["ts"]), "end": float("inf")}
            out.append(open_[d[idk]])
        elif e["type"] in ("fault_cleared", "attack_cleared") and d[idk] in open_:
            open_[d[idk]]["end"] = epoch(e["ts"])
    return out


def score(dataset_dir: str | Path) -> dict:
    dataset_dir, profile, res = Path(dataset_dir), load_profile(), {}
    for tele in sorted(dataset_dir.glob("*.telemetry.jsonl")):
        name = tele.name.removesuffix(".telemetry.jsonl")
        t0 = epoch(json.loads(tele.read_text(encoding="utf-8").splitlines()[0])["ts"])
        wins = _windows(tele.with_name(f"{name}.labels.jsonl"))
        alerts = run_file(tele, profile)
        for a in alerts:
            t = epoch(a["ts"])
            a["in"] = [w["id"] for w in wins if w["start"] <= t <= w["end"] + GRACE_S]
        windows = []
        for w in wins:
            hits = [a for a in alerts if w["id"] in a["in"]]
            first = min((epoch(a["ts"]) for a in hits), default=None)
            windows.append({**w, "start_s": w["start"] - t0, "end_s": w["end"] - t0 if w["end"] != float("inf") else None,
                            "rules": sorted({a["rule_id"] for a in hits}),
                            "ttd_s": None if first is None else round(first - w["start"], 1)})
        res[name] = {"alerts": alerts, "faults": windows}  # key kept as "faults" for backward compatibility
    return res


def _table(name_col: str, rows: list[dict]) -> list[str]:
    L = [f"| Dataset | {name_col} | Target | Window (s) | Detected by | Time to detect (s) |",
         "|---|---|---|---|---|---|"]
    for name, f in rows:
        end = "end" if f["end_s"] is None else f"{f['end_s']:.0f}"
        L.append(f"| {name} | {f['type']} | {f['target']} | {f['start_s']:.0f} to {end} | "
                 f"{', '.join(f['rules']) or '**missed**'} | {f['ttd_s'] if f['ttd_s'] is not None else '-'} |")
    return L


def _pairs_section(res: dict) -> list[str]:
    L = ["## Fault vs attack: look-alike pairs", "",
         ("Two cases where a fault and an attack produce the same symptom in telemetry, scored in this same run, and "
         "what evidence tells them apart."), ""]
    for fault_name, attack_name, symptom in PAIRS:
        if fault_name not in res or attack_name not in res:
            continue
        f_rules = sorted({a["rule_id"] for a in res[fault_name]["alerts"] if a["in"]})
        a_rules = sorted({a["rule_id"] for a in res[attack_name]["alerts"] if a["in"]})
        f_r08 = any(a["rule_id"] == "R08" for a in res[fault_name]["alerts"])
        a_r08 = any(a["rule_id"] == "R08" for a in res[attack_name]["alerts"])
        L += [f"**`{fault_name}` (fault) vs `{attack_name}` (attack)**, both showing: {symptom}.", "",
              (f"- `{fault_name}`: rules fired {f_rules or 'none'}. No Modbus write exists at all; the device reports "
              f"its own fault (R05's `self_report` basis, or the fault forcing a level straight to 100 for R06). "
              f"R08 (unknown Modbus client) {'fired, which would be a surprise here' if f_r08 else 'did not fire'}."),
              (f"- `{attack_name}`: rules fired {a_rules or 'none'}. The device never reports a fault; what shows up "
              f"instead is a `modbus_write` from a client outside the baseline, which R08 "
              f"{'caught' if a_r08 else 'did not catch'}. That write, and its source address, is the evidence that "
              "separates the attack from the fault."), ""]
    return L


def markdown(res: dict) -> str:
    rules = sorted(ALL)
    faults = [(n, f) for n, r in res.items() for f in r["faults"] if f["kind"] == "fault"]
    attacks = [(n, f) for n, r in res.items() for f in r["faults"] if f["kind"] == "attack"]
    L = ["# Detection results", "",
         "Generated by `python tools/make_datasets.py --evaluate`. Do not edit by hand.", "",
         "## Method", "",
         f"- Datasets: {DATASETS_NOTE}",
         (f"- Thresholds (R04, R05, R08) are learned from baseline runs on seeds {list(TRAIN_SEEDS)}; scoring uses "
         f"seeds {list(EVAL_SEEDS)}, so no rule is tuned on the data it is scored on."),
         ("- Rules read only `*.telemetry.jsonl`. Ground truth (`fault_injected`/`fault_cleared` for faults, "
         "`attack_injected`/`attack_cleared` for attacks) sits in `*.labels.jsonl` and is read only by the scorer; "
         "the engine refuses it."),
         (f"- An alert is a true positive if it falls inside a fault or attack window (start to end plus "
         f"{GRACE_S:.0f} s grace); otherwise it is a false positive. A fault or attack is detected if any rule "
         "alerts in its window."),
         ("- Four attacks (`gate_hold_open`, `crusher_stop`, `setpoint_tamper`, `command_replay`) run in dataset "
         "mode: a deterministic Modbus write journal, generated from the attack definition, replayed through the "
         "simulator with no network (attacks/journal.py). The other two (`false_dump_permit`, `telemetry_spoof`) "
         "are simulator-side attacks, applied the same way a fault is. A live wire-mode attack client (one that "
         "opens a socket and connects out) is out of scope for this repository; see docs/security/"
         "phase4_design_note.md."), ""]
    L += ["## Per fault", ""] + _table("Fault", faults)
    L += ["", "## Per attack", ""] + _table("Attack", attacks)
    missed = [f"{n}: {f['type']} on {f['target']}" for n, f in faults + attacks if not f["rules"]]
    L += ["", "## Per rule", "", "| Rule | Alerts | True positives | False positives |", "|---|---|---|---|"]
    for rid in rules:
        al = [a for r in res.values() for a in r["alerts"] if a["rule_id"] == rid]
        tp = sum(1 for a in al if a["in"])
        L.append(f"| {rid} | {len(al)} | {tp} | {len(al) - tp} |")
    L += ["", "## Alerts per dataset", "", "| Dataset | Windows | Detected | Missed | Alerts | False positives |",
          "|---|---|---|---|---|---|"]
    for name, r in res.items():
        det = sum(1 for f in r["faults"] if f["rules"])
        fp = sum(1 for a in r["alerts"] if not a["in"])
        L.append(f"| {name} | {len(r['faults'])} | {det} | {len(r['faults']) - det} | {len(r['alerts'])} | {fp} |")
    by_ds = defaultdict(list)
    for name, r in res.items():
        for a in r["alerts"]:
            if not a["in"]:
                by_ds[name].append(f"{a['rule_id']} at {a['ts'][11:19]} on {a['source']}: {a['summary']}")
    L += ["", "## False positives", ""]
    L += [f"- **{k}**: {v}" for k, vs in by_ds.items() for v in vs] or ["None."]
    L += ["", "## Missed", ""] + ([f"- {m}" for m in missed] or ["None."])
    L += [""] + _pairs_section(res)
    L += ["## Limits", "",
          ("- Snapshot-based rules (R04 to R06) see devices every 10 s, so time to detect cannot be below that; R04 "
          "needs two snapshots."),
          ("- \"Detected by\" counts any rule alerting inside the window, not that the rule names the right cause. "
          "Read the rule docstrings for what each alert means."),
          ("- R05 catches both gate faults through the gate's own fault report (`basis: self_report`), because a "
          "stuck-closed gate is never commanded in the simulator. Its behavioural checks are covered by unit tests, "
          "not by this table, and matter more against attacks."),
          ("- A window includes a 60 s grace, so alerts from a neighbouring fault or attack can land in it."),
          ("- One short run per scenario on a 4-truck fixture site. These are working figures to show the method, "
          "not tuned or statistically meaningful rates."),
          ("- `false_dump_permit` has no telemetry-side detection yet: the permit is read-only in the register map "
          "and nothing here cross-checks it against the true level. This is a known, stated gap, not an oversight."),
          ("- `telemetry_spoof` is caught by R09 only when the targeted truck is actually moving when the attack "
          "starts; a spoof that begins while a truck is stationary leaves no visible inconsistency in this telemetry."),
          ""]
    return "\n".join(L)


DATASETS_NOTE = ("fixed-seed 1800 s runs of the fixture site (4 trucks), baseline plus one dataset per fault type and "
                 "one per attack type")


def main(dataset_dir: str | Path, out: str | Path) -> None:
    res = score(dataset_dir)
    Path(out).write_text(markdown(res), encoding="utf-8", newline="\n")
    print(f"wrote {out}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "out/datasets", "docs/security/detection_results.md")
