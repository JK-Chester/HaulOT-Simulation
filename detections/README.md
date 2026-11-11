# detections/

Detections on the HaulSim telemetry stream, scored against ground truth. Built in Phase 1.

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

Each rule's docstring states what it detects, the logic, known false positives and the response action.

- **Telemetry only.** Rules read `*.telemetry.jsonl`. `fault_injected` and `fault_cleared` are ground truth, kept in
  `*.labels.jsonl`; the engine refuses them and a test checks that no rule code touches them.
- **Train/test split.** Thresholds in `baseline_profile.json` are learned from baseline seeds 1001 to 1003; scoring
  uses seeds 42 and 43.
- **Results:** `docs/security/detection_results.md` (generated, do not edit by hand).

## Network detections

`detections/network/` holds detections on Modbus/TCP captures (allowlist checker, Suricata rules, Zeek script); see its README.
