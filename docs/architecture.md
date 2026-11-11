# Architecture

```
scenario.yaml ──► config.Scenario ──► sim.Simulation ──► OutputAdapter ──► JSONL (stdout + file)
site.geojson  ──► graph.RoadGraph ─┘        │                  └─ (phase 2: MQTT / Modbus adapters)
                                            ├─ Dispatcher   (faces, routes, reroutes)
                                            ├─ Truck × N    (state machine, safe-stop rules)
                                            ├─ Devices      (BoomGate, CommsTower, CrusherBin)
                                            └─ FaultScheduler
```

## Tick order (`Simulation.step`)

1. Faults due now are applied or cleared (`fault_injected` / `fault_cleared`).
2. Gate inputs: `vehicle_present` (a truck is on the gated edge) and an open request (a truck at
   the edge's start node asked last tick). Gates then tick, as do towers and the crusher.
3. Dispatcher releases idle trucks (staggered by `dispatch_stagger_s`).
4. Trucks tick in ID order: heartbeat through the nearest live tower in range, safe-stop checks,
   then movement or the state action.
5. Tower `connected_trucks` is recounted; periodic telemetry and snapshots are emitted.

## Truck state machine

`IDLE → TRAVEL_TO_FACE → QUEUE → LOADING → TRAVEL_LOADED → QUEUE → DUMPING → TRAVEL_EMPTY → QUEUE …`

`STOPPED_SAFE` can be entered from any `TRAVEL_*` state and returns to the state it left.
`trucks.TRANSITIONS` is the single transition table; an illegal move raises. `FAULT` and
`MAINTENANCE` exist in the table and enum but nothing triggers them in phase 1.

Safe-stop reasons (each emits `safe_stop` once on entry and a `state_change` with
`reason: recovered` when the cause clears):

| reason | condition |
|---|---|
| `heartbeat_lost` | no heartbeat ack for `heartbeat_timeout_s` (no tower in range, tower down or too slow, packet loss, or `heartbeat_drop`) |
| `gate_blocked` | next edge's gate is stuck closed and the dispatcher has no alternative route |
| `min_gap` | another truck ahead on the same edge and direction closer than `min_gap_m` |
| `exclusion_zone` | truck position inside an active polygon from the scenario |

A gate that is merely closed is not a safe stop: the truck requests it open and waits. When a gate
is stuck closed the dispatcher reroutes if another path exists (`dispatch` event, `kind: reroute`).
Edges flagged `single_lane` hold at most one truck; others enforce the minimum gap on entry.

## Determinism

All randomness comes from `random.Random("<seed>:<component>")` instances (one per truck, two per
tower). Timestamps are derived from the tick count plus the scenario `start_time`, never the wall
clock. `speed` only paces real time; it does not change results. Floats are rounded at emit time.

## Extending (phases 2 to 4)

* Subclass `OutputAdapter` (`emit(Event)`, `close()`); `run_scenario` currently builds `JsonlAdapter`.
* `Device.snapshot()` is a flat dict of scalars and `handle_command(name, value)` is the write path,
  so a Modbus server can mirror them per `docs/register_maps.md` and route writes back as commands.
* Tower and gate faults are plain `Fault` models, so an API can inject them at runtime through
  `FaultScheduler` or `device.apply_fault`.
