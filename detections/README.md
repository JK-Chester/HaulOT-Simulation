# detections/

Detections on the HaulSim telemetry stream, scored against ground truth. Built in Phase 1; R08 and R09 added in Phase 4
for the wire-mode and simulator-side attacks.

```bash
python tools/make_datasets.py --evaluate     # labelled datasets, baseline profile, docs/security/detection_results.md
python -m haulsim detect out/datasets/packet_loss.telemetry.jsonl [--rules R01,R04]
```

| Rule | Detects | Evidence |
|---|---|---|
| R01 | tower outage | tower `status` = down |
| R02 | heartbeat loss cluster | 2+ trucks `heartbeat_lost` through one tower within 40 s |
| R03 | single-truck heartbeat loss | one truck stops while its tower is healthy and others are fine |
| R04 | latency / packet-loss degradation | tower snapshots over thresholds learned from baseline runs |
| R05 | gate anomaly | commanded-open-but-closed, open-with-no-vehicle, and (weakest) self-reported fault |
| R06 | crusher inconsistency | level jumps 15+ points with no dump event |
| R07 | fleet stall | half the fleet or more in `STOPPED_SAFE` for 20 s |
| R08 | Modbus write from an unknown client (A1, A4, A5) | `modbus_write` from a client not in the learned allowlist |
| R09 | telemetry inconsistency (A3, `telemetry_spoof`) | position frozen for 6+ s while reported speed stays above 3 km/h |

Each rule's docstring states what it detects, the logic, known false positives and the response action.

- **Telemetry only.** Rules read `*.telemetry.jsonl`. `fault_injected`/`fault_cleared` and `attack_injected`/
  `attack_cleared` are ground truth, kept in `*.labels.jsonl`; the engine refuses them and a test checks that no rule
  code touches them.
- **Train/test split.** Thresholds in `baseline_profile.json` (including R08's `modbus_clients`) are learned from
  baseline seeds 1001 to 1003; scoring uses seeds 42 and 43.
- **Attacks (Phase 4).** `gate_hold_open`, `crusher_stop`, `setpoint_tamper` and `command_replay` run in dataset mode:
  a deterministic Modbus write journal (`attacks/journal.py`, no network) replayed through the simulator, so the same
  device effects and `modbus_write` events a live attack would cause show up with no socket ever opened.
  `false_dump_permit` and `telemetry_spoof` are plain simulator-side attacks. `false_dump_permit` has **no telemetry-side
  detection yet** — a known, stated gap, see `docs/security/detection_results.md`.
- **Results:** `docs/security/detection_results.md` (generated, do not edit by hand).

## Network detections

`detections/network/` holds detections on Modbus/TCP captures (allowlist checker, Suricata rules, Zeek script); see its README.
