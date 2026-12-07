# docs/security/incidents/

One incident report per Phase 4 attack: timeline, how it was detected, operational impact, the control it maps to in
`risk_register.md`, and a verified ATT&CK for ICS mapping. Two are paired with a look-alike fault to show the
evidence that tells them apart (see `detection_results.md`'s own "fault vs attack" section for the same comparison,
generated from the same run).

| Report | Attack | Paired fault |
|---|---|---|
| `A1_gate_hold_open.md` | Repeated unauthorised gate-open commands | `gate_stuck_open` |
| `A1_crusher_stop.md` | Unauthorised crusher stop | `crusher_full` |
| `A4_setpoint_tamper.md` | Crusher alarm threshold tampered, then restored | none |
| `A5_command_replay.md` | A legitimate command sequence replayed out of context | none |
| `A6_polling_flood.md` | A flood of reads (and why it cannot reach the simulation) | none |

`A2` (`false_dump_permit`) and `A3` (`telemetry_spoof`) are covered in `detection_results.md` and `threat_model.md`
rather than a separate report each: A2 is a stated, undetected gap; A3 is detected by R09 and discussed there.
