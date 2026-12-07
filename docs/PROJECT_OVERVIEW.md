# HaulSim OT: complete project overview

## 1. What this is

HaulSim OT is a **fictional autonomous haulage simulation** of an open-pit mine ("Salt Lake Pit"). It exists
so you can practise **OT/ICS security analysis**: you watch a realistic but invented mine operate, inject
faults and attacks into its simulated devices, and study how the operation reacts. The intended use is
educational and defensive: building and testing detection and response ideas before they meet a real site.

**Ground rules**

- The geography is loosely inspired by an open-pit gold mine in the WA Goldfields, but the site, roads, devices,
  IDs and values are invented and approximate. Nothing comes from site access or any real operator's systems.
- No satellite imagery is stored in the repo. Basemap tiles in the 2D viewer load at runtime from a provider.
- Scenarios only ever affect **simulated devices**. Nothing in the project talks to real equipment.

## 2. What it can do today

| Capability | Status |
|---|---|
| Route graph, haul trucks with a state machine, three device emulators | Done (phase 1) |
| Fault injection (tower down, latency, packet loss, stuck gates, heartbeat drop, crusher full) | Done |
| Deterministic JSON Lines event output | Done |
| Live 2D viewer with road editor and a manual "Trigger event" panel | Done |
| Live 3D viewer (terrain, pit, buildings, trucks, dust, night mode) with a 3D site editor | Done |
| Run on another site (any lat/lon starter network) | Done |
| **Modbus TCP server / MQTT adapters** | **Not built yet** (phase 2, planned) |
| Dashboard beyond the viewers, scripted attack scenarios | Not built yet (later phases) |

Important for Wireshark work: **the simulation currently produces no Modbus TCP traffic.** The register layout
is already designed (`docs/register_maps.md`) and an adapter interface exists (`haulsim/output/base.py`), but
nothing listens on port 502 yet.

## 3. Quick start

Python 3.11+ is required.

```bash
cd haulsim-skyline
python -m venv .venv && source .venv/bin/activate      # Windows: py -m venv .venv; .venv\Scripts\activate
pip install -e ".[dev]"
python -m haulsim validate-graph config/site.geojson   # checks the road graph
python -m haulsim run config/scenario_baseline.yaml    # writes out/events.jsonl
pytest
```

Live, with the 3D viewer (the setup used in this project):

```bash
python -m haulsim live config/scenario_xl.yaml --speed 5
```

Then open <http://localhost:8765/viewer/3d.html> (add `?v=N` if the browser shows an old copy).
The server listens on `127.0.0.1` only. The 2D viewer is at `/viewer/index.html`.

`run` options: `--out FILE`, `--seed N`, `--speed N` (sim seconds per real second, 0 = as fast as possible),
`--duration S`, `--quiet`. The same seed gives byte-identical output.

## 4. How the simulation works

```
scenario.yaml ──► Scenario ──► Simulation ──► OutputAdapter ──► JSONL (stdout + file)
site.geojson  ──► RoadGraph ─┘      │                    └─ (planned: MQTT / Modbus adapters)
                                    ├─ Dispatcher    faces, routes, reroutes
                                    ├─ Truck × N     state machine and safe-stop rules
                                    ├─ Devices       BoomGate, CommsTower, CrusherBin
                                    └─ FaultScheduler
```

**Tick order** (one tick = 1 simulated second by default):

1. Faults due now are applied or cleared.
2. Gate inputs update (vehicle present, open requests), then gates, towers and the crusher tick.
3. The dispatcher releases idle trucks (staggered).
4. Trucks tick in ID order: heartbeat through the nearest live tower, safe-stop checks, then movement.
5. Tower connection counts are recounted and periodic telemetry and snapshots are emitted.

**Truck states:** `IDLE → TRAVEL_TO_FACE → QUEUE → LOADING → TRAVEL_LOADED → QUEUE → DUMPING → TRAVEL_EMPTY → QUEUE …`
`STOPPED_SAFE` can interrupt any travel state and returns to the state it left.

**Safe-stop reasons**

| Reason | Condition |
|---|---|
| `heartbeat_lost` | No heartbeat acknowledgement within `heartbeat_timeout_s` (no tower in range, tower down or too slow, packet loss, or a `heartbeat_drop` fault) |
| `gate_blocked` | The next road's gate is stuck closed and there is no alternative route |
| `min_gap` | Another truck is ahead on the same road and direction, closer than `min_gap_m` |
| `exclusion_zone` | Truck is inside an active exclusion polygon |

A gate that is merely closed is not a safe stop: the truck requests it open and waits. If a gate is stuck closed
the dispatcher reroutes when another path exists.

**Devices**

- **BoomGate (`GATE-nn`):** closed / opening / open / closing / fault, position %, interlock with vehicles.
- **CommsTower (`TWR-nn`):** status (down / degraded / up), latency, packet loss, CPU, memory, connected trucks.
- **CrusherBin (`CRUSHER-nn`):** idle / running / full, fill level, dump permitted, high-level alarm.

**Determinism:** all randomness is seeded per component; timestamps come from the tick count, never the wall
clock. `speed` only paces real time and does not change results.

**Limits:** trucks follow the graph at a speed set by road limit, grade, load and small seeded noise; there is no
vehicle dynamics. `FAULT` and `MAINTENANCE` states exist but nothing triggers them yet.

## 5. Output format

One JSON object per line: `{"ts", "type", "source", "data"}`, where `ts` is ISO 8601 simulated time.

- Periodic: `truck_telemetry`, `device_snapshot`
- On change: `state_change`, `safe_stop`, `dispatch`, `alarm`, `dump`, `fault_injected`, `fault_cleared`

## 6. Scenarios and fault injection

Scenario YAML fields (all optional): `seed`, `duration_s`, `speed`, `trucks`, `site`, `output`,
`heartbeat_timeout_s`, `tick_s`, `telemetry_interval_s`, `min_gap_m`, `headway_s`, `queue_gap_m`,
`tower_range_m`, `exclusion_zones`, `faults`.

Fault types: `tower_down`, `latency_spike` (`value_ms`), `packet_loss` (`value_pct`), `gate_stuck_closed`,
`gate_stuck_open`, `heartbeat_drop` (target a truck, e.g. `HT-02`), `crusher_full`. Every fault logs a start and
an end event and is reversible.

| File in `config/` | What it is |
|---|---|
| `scenario_baseline.yaml` | No faults. Trucks loop face → crusher/dump → face (small demo site) |
| `scenario_tower_failure.yaml` | TWR-02 down (safe-stops, recovery), latency spike on TWR-01, GATE-01 stuck closed |
| `scenario_large.yaml`, `scenario_xl.yaml` | Busier sites. XL: 4 pit faces, 2 dumps, 2 workshops, 12 towers, 8 trucks, 3 gates |
| `site*.geojson`, `fictional_site.geojson` | Road graphs (nodes and roads) |

## 7. The live server and its API

`python -m haulsim live …` runs the simulation paced in real time and serves the repo over HTTP on `127.0.0.1:8765`.

| Endpoint | Purpose |
|---|---|
| `GET /api/site` | Current road graph (GeoJSON) |
| `GET /api/info` | Fault types, valid targets, truck count, tower range |
| `GET /api/events?since=N` | Events from index N; also returns epoch, paused flag and current speed |
| `POST /api/fault` | Inject one fault now (`type`, `target`, `duration`, `value_ms`, `value_pct`) |
| `POST /api/pause` | Pause or resume (`paused`) |
| `POST /api/speed` | **New:** set pacing, 0.1 to 20 sim seconds per real second (`speed`) |
| `POST /api/settings` | Change fleet size (`trucks`, 1 to 9); restarts the run |
| `POST /api/graph` | Save an edited road graph, validate it and restart |

POST requests must be `application/json`, which forces a CORS preflight so other websites cannot post to it.

## 8. The viewers

### 2D viewer (`viewer/index.html`)
Roads drawn over OpenStreetMap or Esri imagery (loaded in the browser at runtime), a road/site editor, a
**Trigger event** panel for injecting faults, a **Go to** lat/lon box and a fleet-size control. The hand-drawn
graph will not line up exactly with real roads on a basemap.

### 3D viewer (`viewer/3d.html`, loads Three.js from the jsDelivr CDN)

- **World:** terrain solved from road grades (elevations by least squares), a benched pit with a salt lake,
  baked shadows, textured gravel roads with berms, arid vegetation, distant hills, night mode.
- **Facilities:** crusher, workshops, gates with animated booms, comms towers with coverage rings that turn
  red when a tower is down, processing plant, tailings storage, solar farm, admin and gatehouse, laydown yard,
  explosives magazine.
- **Trucks:** autonomous haul trucks that steer, pitch, roll, raise their tray to dump, show a heaped load and
  throw up dust. Positions are interpolated between simulation samples.
- **Editing:** an **Edit site** mode to place nodes, draw roads (straight or curved), set speed, grade, one-way,
  single lane and gate id, bulldoze, undo/redo. **Apply** writes the site file and restarts the simulation.
- **Controls:** drag to pan, right-drag to rotate/tilt, wheel to zoom at the cursor, double-click to zoom in.
  Keys: `O` overview, `F` follow, `N` night, `Esc` back to the previous view.

## 9. Changes made in this working session

**Facility realism.** Processing plant, tailings storage and admin area rebuilt with cladding, thickeners,
leach tanks, banded stacks, a raised conveyor gallery, pipe racks, a substation, sloped tailings walls with a
beach and decant pond, spigot line and decant tower, and a detailed office compound.

**Ten viewer and server updates**

1. **Better intersections:** larger blended gravel pads at junctions; edge berms stop short of them.
2. **Clearer dashboard:** summary tiles (trucks moving, average speed, safe stops, equipment problems), plain-language
   truck states, separate Gates, Crusher and Radio-tower sections, collapsible help and heights.
3. **Truck speed data:** km/h and load columns with speed bars; the selected-truck card shows speed against the
   road limit and the truck's peak speed.
4. **Edit site button** moved into the side panel so it no longer hides the selected-truck card; the editing toolbar
   only appears while editing.
5. **Esc** returns to the view you had before clicking a truck.
6. **Depth slider** shows only while editing and resets when you finish.
7. **Speed control:** 1×, 2×, 5×, 10×, 20× selector backed by the new `/api/speed` endpoint.
8. **Truck model:** fenders, hoist rams, fuel tanks, tail lights, mirrors, hazard-striped bumper, deck rails.
9. **Map limits:** the camera cannot travel far from the modelled area and zoom-out is capped.
10. **Crusher fix:** the hopper now sits at the end of the road so trucks stop short of it; the conveyor and ore pile
    run to the side instead of across the haul road.

**Smoother playback at 1×.** Playback now runs at the server's exact speed and eases its delay toward one sample
interval plus polling jitter (about 1.8 s at 1×), instead of estimating the speed and hitting hard limits that froze
trucks between samples.

**Backups:** `viewer/3d.html.bak`, `.bak2`, `.bak3` hold earlier versions of the 3D viewer.

## 10. Using it on another site

```bash
python -m haulsim new-site -31.95 115.86 --out config/my_site.geojson
python -m haulsim live config/scenario_baseline.yaml --site config/my_site.geojson
```

Saving an edited site is rejected until it has at least a workshop, crusher, dump and pit face, all connected by roads.

## 11. Using it for OT security work

What works now:

- Inject faults manually (viewer panel) or from a scenario and watch trucks safe-stop, queue, reroute and recover.
- Record `out/*.jsonl` and replay or analyse it offline, for example to build detections on heartbeat loss,
  gate faults and latency.
- Compare behaviour at different speeds with the same seed; results are identical.

What needs the planned Modbus phase:

- Capturing **Modbus TCP** in Wireshark inside an isolated VM. The intended design: a `pymodbus` server mirroring each
  device's `snapshot()` per `docs/register_maps.md`, writes routed back through `handle_command`, bound to loopback
  by default with a configurable address for a host-only VM network, plus a small SCADA/HMI client to generate
  traffic in both directions.

Keep any future networked version on an isolated host-only network, never on a production or shared network.

## 12. Project layout

```
haulsim/            simulation package
  sim.py            world and run loop
  trucks.py         truck state machine, TRANSITIONS table
  dispatcher.py     faces, routes, reroutes
  graph.py          road graph (GeoJSON in, validation)
  faults.py         fault models and scheduler
  devices/          gate.py, tower.py, crusher.py, base.py
  output/           base.py (adapter interface), jsonl.py
  live.py           paced run + HTTP API + static server
  newsite.py        starter network at any lat/lon
config/             scenarios and site GeoJSON files
viewer/             index.html (2D), 3d.html (3D), editor.html
docs/               architecture.md, register_maps.md, this file
tests/              test_devices.py, test_graph.py, test_sim.py
tools/              site generators and road-drawing notes
```

## 13. Troubleshooting

- **Blank or old page:** add `?v=N` to the URL; the server also sends `no-cache`.
- **3D page stays on "Loading terrain…":** the terrain build takes 10 to 15 seconds; Three.js needs internet access
  (jsDelivr CDN).
- **Port 8765 already in use:** stop the previous server first, or another program is holding it.
- **Directory listing instead of the viewer:** the viewer is at `/viewer/3d.html`, not `/`.
- **Choppy motion:** try the Eco quality setting; the 3D view is GPU-heavy on weak machines.
- **Tests:** `pytest` (SETUP.md expects 23 passing; not re-run in this session).

## 14. Security lab build (docs/SECURITY_LAB_PLAN.md)

The project is being extended phase by phase into an OT security practice environment.

| Phase | Topic | Status |
|---|---|---|
| 0 | Baseline: git, tests, golden-output and determinism guards, folders | Done (tag `v0.1-baseline`) |
| 1 | Detections on the event log, scored against ground truth | Done |
| 2 | Reference architecture, threat model, risk register | Done |
| 3 | Modbus TCP and captures for Wireshark | Done in the repo; real-capture checks still need your VM (see 3b) |
| 4 | Attack scenarios, incident reports | Done (dataset mode; no live wire-mode client built) |
| 5 | Packaging for publication | Done (tag v1.0) |

Phase 0 added `tests/test_golden.py` (a sha256 of the baseline run, and identical bytes across pacing speeds),
the `detections/`, `attacks/`, `lab/` and `docs/security/` folders, and `CLAUDE.md` with the standing rules.
Tests: 25 passing. Remember: until Phase 3, the simulation still produces no Modbus traffic.

### Phase 1: detections (done)

- `detections/` holds the engine and rules R01 to R07 (see `detections/README.md`); `python -m haulsim detect <telemetry.jsonl>`
  runs them.
- `python tools/make_datasets.py --evaluate` builds labelled datasets on the frozen fixture site (baseline, tower
  failure, packet loss, stuck-open gate, heartbeat drop, crusher full), splits each into telemetry and labels, learns
  thresholds from separate baseline seeds, and writes `docs/security/detection_results.md`.
- Result: every injected fault type is detected, and both baseline datasets raise zero alerts.
- Finding: a stuck-closed gate is never commanded open (trucks stop first), so only the gate's own fault report reveals
  it. R05 therefore has a self-report check, tagged `basis: self_report`, besides its behavioural checks.
- Tests: 38 passing.

### Phase 2: architecture and threat model (done, documents only)

- `docs/security/`: `architecture.md` (six zones, nine conduits, Mermaid diagram), `asset_inventory.md`, `threat_model.md`
  (23 threats, `TM-01` to `TM-23`), `realism_notes.md` and `risk_register.md` (14 rated risks).
- ATT&CK for ICS references were checked on attack.mitre.org (2026-11-11). The current list uses `T1692` Unauthorized
  Message, `T1691` Block Operational Technology Message and `T1695` Block Communications; older IDs such as `T0855` are
  not on it.
- Gaps the threat model makes visible: integrity attacks (forged status, forged permit, forged reporting) have no
  detection yet, which is what Phase 4 is for.

### Phase 3a: Modbus TCP server (done)

- `python -m haulsim live <scenario> --modbus` serves the gates, towers and crusher over Modbus TCP on
  `127.0.0.1:5020` by default (`haulsim/output/modbus.py`, stdlib only). Layout and unit IDs: `docs/register_maps.md`.
- Writes are queued by the network thread and applied at the start of the next tick; each attempt is a `modbus_write`
  event and a journal line, and `--modbus-replay` reproduces a run byte for byte. With no client, output is identical to
  a run without `--modbus` (golden test).
- `lab/hmi_client.py` produces the normal poll-and-command traffic from `127.0.0.2`.
- Verified here with pymodbus 3.16.2 as an independent client and end to end over `127.0.0.2`. **Not verified:** how
  Wireshark decodes it (no capture tools on this machine); that needs the VM.
- Tests: 50 passing. Still to do (3b): capture scripts, VM guide, network detections, Wireshark walkthrough. MQTT truck
  link deferred.

### Phase 3b: captures, network detections, walkthrough (done in the repo, untested against real captures)

- `lab/capture.sh` and `lab/capture.ps1` capture the lab port; `lab/README.md` has the two-VM host-only guide.
- `detections/network/`: a standard-library pcap and pcapng reader and an allowlist checker (N01 to N03), **tested** on
  synthetic captures built from real client request bytes. Suricata rules and a Zeek script are written but **untested**
  (marked `TODO: verify`). The Wireshark walkthrough lists display filters checked against the field reference but
  not run in Wireshark.
- Tests: 62 passing. MQTT truck link still deferred.
- **Still needs your VM:** a real capture decoded in Wireshark, the baseline allowlist run on it, and the Suricata/Zeek
  rules tried against it.

### Phase 4: attack scenarios (done, dataset mode; no live network attack client)

- A live wire-mode attack client (one that opens a socket and sends timed commands from the command line) is **not**
  in this repository. That content was stopped by a safety classifier partway through generation; the decision was
  to not retry it, even reworded, and to build the equivalent coverage without one. `attacks/common.py` (the address
  guard) remains, for any such client built outside this session.
- Instead, four attacks (`gate_hold_open`, `crusher_stop`, `setpoint_tamper`, `command_replay`) run in **dataset
  mode**: `attacks/journal.py` generates a deterministic Modbus write journal (pure data, no network), replayed
  through the existing `FieldbusBridge(replay=...)`. This produces the exact same device effects and `modbus_write`
  events a live attack would, with no socket ever opened and byte-identical output for a given seed.
- `false_dump_permit` and `telemetry_spoof` (A2, A3) are plain simulator-side attacks (new `FaultType` members,
  applied the same way a fault is). `polling_flood` (A6) is network-only: it cannot reach the simulation at all,
  because the Modbus bridge answers reads from a cached copy of device state. That's a finding in itself.
- `attack_injected`/`attack_cleared` join the ground-truth event types alongside `fault_injected`/`fault_cleared`.
- Two new telemetry rules: **R08** (Modbus write from a client outside the learned allowlist, catches A1, A4, A5)
  and **R09** (position frozen while reporting non-zero speed, catches A3 when the truck is moving when it starts).
  One new network rule: **N04** (request rate far above the baseline, A6).
- `false_dump_permit` has **no telemetry-side detection** (a stated gap, not an oversight).
- Two fault-vs-attack pairs are scored and written up: `gate_stuck_open` vs `gate_hold_open`, `crusher_full` vs
  `crusher_stop`. `detection_results.md` now has a generated "Fault vs attack: look-alike pairs" section.
- Five incident reports in `docs/security/incidents/`.
- Tests: 97 passing (was 62 at the end of Phase 3b).

### Phase 5: packaging for publication (done)

- README.md rewritten: purpose, an honest "what this is and is not" section, the architecture diagram, a five-minute
  quick start, and links to the security artefacts.
- `docs/security/INDEX.md` lists every security artefact with one line each.
- `Makefile` wraps `test`, `lint`, `datasets`, `detect`, `lab`, `capture`, `clean`.
- `LICENSE` (MIT) and `SECURITY.md` added.
- `.github/workflows/ci.yml` runs `ruff check .` and `pytest -q` on push/PR, Python 3.11 and 3.12.
- Publication scan: no personal paths, emails, or real org names found in tracked files; no `.pcap`/`.pcapng` files
  tracked; `out/` is gitignored. One pre-existing binary, `config/fictional_site.png` (5.6 MB, a procedurally
  generated demo image, already documented and reproducible via `tools/make_fictional_site.py`), not removed, but
  worth knowing about if repo size matters. Git commit authorship in history is the user's own identity, left as is.
- Verified, not just written: a real fresh `git clone` of this commit, followed by the README's quick start exactly
  (`pip install -e ".[dev]"`, `pytest`, `python tools/make_datasets.py --evaluate`, `ruff check .`), passes with no
  extra steps. GitHub Actions itself was not run (no push to a real remote from this session), but the same commands
  the workflow runs were verified locally on the fresh clone.
- Tagged `v1.0`.
