# attacks/

Attack tooling for Phase 4, defensive practice against the simulator's own devices.

| File | What it is |
|---|---|
| `common.py` | The address guard: fails closed on anything but loopback or an explicitly named private network. No live wire-mode client exists in this repository (see docs/security/phase4_design_note.md for why); this module is still what any future one must route through. |
| `journal.py` | Deterministic Modbus write journals for `gate_hold_open`, `crusher_stop`, `setpoint_tamper` and `command_replay` — pure data, no network, replayed through `FieldbusBridge(replay=...)` so the same device effects and `modbus_write` events a live attack would cause show up with no socket opened. |

`false_dump_permit` and `telemetry_spoof` (A2/A3) need no journal: they are ordinary simulator-side attacks, scheduled
from a scenario's `attacks:` list exactly like a fault. `polling_flood` (A6) is network-only; see
`detections/network/README.md`.

See `detections/datasets.py` for how these are wired into the labelled datasets, and
`docs/security/incidents/` for one write-up per attack.
