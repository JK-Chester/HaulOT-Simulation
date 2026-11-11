# Asset inventory: Salt Lake Pit (fictional)

Every asset in the reference architecture ([architecture.md](architecture.md)), with its zone, function, interfaces and
what happens if it is lost or manipulated. Threat IDs (`TM-nn`) point to [threat_model.md](threat_model.md).

Counts are for the XL site (`config/scenario_xl.yaml`): 3 gates, 12 towers, 1 crusher, 8 trucks. The small fixture site
has fewer. Interfaces marked *planned* do not exist until Phase 3.

Status: **Simulated** (code exists), **Stand-in** (lab plays the role), **Documentary** (architecture only). The
"if lost" and "if manipulated" columns describe the consequence **at a real site**; the simulator has no physics, so
what it actually shows is stated in the threat model.

## Simulated devices

| Asset | Zone | Function | Interfaces | If lost | If manipulated | Threats |
|---|---|---|---|---|---|---|
| `GATE-01` to `GATE-03` (boom gate controller) | Z4 | Controls access on a gated road; opens on a truck's request; refuses to close while a vehicle is present | Today: `snapshot()` (`state`, `position_pct`, `cmd_open`, `vehicle_present`, `fault_code`) and `handle_command("open")`. Planned: Modbus TCP, register map in `docs/register_maps.md`. Truck request path: C8 | Trucks stop at the gate or reroute; production on that road halts | Open at the wrong time defeats access control and the vehicle interlock; held closed stops haulage; a forged status hides either | TM-01, TM-02, TM-03, TM-06, TM-16, TM-17 |
| `TWR-01` to `TWR-12` (comms tower) | Z5 | Carries truck heartbeat and telemetry between the fleet and control | Today: `snapshot()` (`status`, `latency_ms`, `packet_loss_pct`, `cpu_pct`, `mem_pct`, `connected_trucks`), faults only; read-only. Radio link C7, backhaul C6 | Trucks only that tower covers lose their heartbeat and safe-stop | Added latency or loss degrades heartbeats; a rogue or spoofed tower can impersonate the network | TM-07, TM-08, TM-09, TM-10, TM-06 |
| `CRUSHER-01` (bin controller) | Z4 | Receives ore dumps, tracks bin level, grants or refuses dump permission, raises a high-level alarm | Today: `snapshot()` (`level_pct`, `status`, `high_level_alarm`, `dump_permitted`, `running`), `start`/`stop`. Planned: Modbus TCP | Dumps blocked, trucks queue, production stops | False permit risks overfilling and equipment damage; false full stops production; tampered alarm threshold hides overfill | TM-04, TM-05, TM-06, TM-16, TM-17, TM-19 |
| `HT-01` to `HT-08` (truck onboard controller) | Z6 | Drives the route, reports position and heartbeat, safe-stops when the heartbeat is lost or the road ahead is blocked | Today: `truck_telemetry` (position, speed, heading, payload, state, `heartbeat_seq`, `serving_tower`). Radio link C7, dispatch C9 | One truck out of service; if its link is the problem, a stopped truck on the road | Spoofed reporting misleads dispatch; spoofed commands redirect a truck; tampered firmware attacks the last line of defence | TM-11, TM-12, TM-13, TM-23 |
| Dispatcher (fleet management and dispatch stand-in) | Z3 | Sends trucks to faces, dumps and the crusher; reroutes around a stuck gate; releases idle trucks | Today: `dispatch` events, internal calls to trucks. C6, C9 | Trucks finish their route and stop; no new work | Wrong destinations, trucks into closed areas, blocked roads | TM-12, TM-13, TM-14, TM-15 |

## Stand-in and documentary assets

| Asset | Zone | Status | Function | If lost | If manipulated | Threats |
|---|---|---|---|---|---|---|
| SCADA / HMI | Z3 | Stand-in (lab HMI client, Phase 3) | Polls plant devices, sends operator commands | Operators lose plant visibility | Commands issued in an operator's name; alarms hidden | TM-15, TM-16, TM-19 |
| Engineering workstation | Z3 | Documentary | Changes logic, setpoints and configuration on plant controllers | No configuration changes possible | Program or parameter changes with lasting effect | TM-06, TM-18 |
| Historian replica (the event log `out/events.jsonl` stands in) | Z2 | Stand-in | Holds a copy of operational data for engineers and reports | Loss of history and reports | Altered or deleted evidence; false reports | TM-20, TM-22 |
| Remote access jump host | Z2 | Documentary | Single controlled entry point for remote support | No remote support | Entry point into operations control | TM-14, TM-22 |
| Mine planning and ERP | Z1 | Documentary | Plans and production reporting | Business disruption, no direct process effect | A path from IT into OT if conduits are weak | TM-22 |

## Lab-only assets (not part of the mine)

| Asset | Function | Risk | Threats |
|---|---|---|---|
| Live server API (`127.0.0.1:8765`) | Injects faults, changes speed, restarts the run, rewrites the site file; unauthenticated | Anyone who can reach it controls the simulation. Must stay on loopback | TM-21 |
| Detection baseline profile (`detections/baseline_profile.json`) | Thresholds that detections depend on | Wrong thresholds blind or flood the detections | none (lab integrity only) |

## Coverage check

Every simulated device type appears above and in at least one threat: gates (TM-01 to TM-03, TM-06, TM-16, TM-17),
towers (TM-07 to TM-10), crusher (TM-04 to TM-06, TM-16, TM-17, TM-19), trucks (TM-11 to TM-13, TM-23) and the dispatcher
(TM-12 to TM-15).
