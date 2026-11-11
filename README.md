# HaulSim OT

A fictional autonomous haulage simulation ("Salt Lake Pit") for OT/ICS security analysis practice.
Phase 1 is the simulation core: a route graph, haul trucks, three device emulators, fault injection
and JSON Lines output. Protocols, dashboard and attack scenarios come in later phases.

**Ground rules.** The geography is loosely inspired by an open-pit gold mine in the WA Goldfields
(centre about -29.08, 122.42), but the site, roads, devices, IDs and values are all invented and
approximate. Nothing here comes from site access or any real operator's systems, and no satellite
imagery is stored in the repo. Scenarios only affect simulated devices.

## Quick start

Python 3.11+.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e '.[dev]'
python -m haulsim validate-graph config/site.geojson
python -m haulsim run config/scenario_baseline.yaml          # writes out/events.jsonl
python -m haulsim run config/scenario_tower_failure.yaml --quiet
pytest
```

`run` options: `--out FILE`, `--seed N`, `--speed N` (sim seconds per real second, 0 = as fast as
possible), `--duration S`, `--quiet` (file only, no stdout). The same seed gives byte-identical output.

## Output

One JSON object per line: `{"ts", "type", "source", "data"}`. Types: `truck_telemetry` and
`device_snapshot` (periodic); `state_change`, `safe_stop`, `dispatch`, `alarm`, `dump`,
`fault_injected`, `fault_cleared` (on change). `ts` is ISO 8601 simulated time.

## Live viewer and manual triggers

```bash
python -m haulsim live config/scenario_baseline.yaml --speed 20   # then open the printed URL
```

Runs the simulation paced in real time and serves `viewer/index.html` on localhost (127.0.0.1 only).
The viewer draws the roads over OpenStreetMap or Esri World Imagery (satellite) tiles, chosen in the viewer (loaded in your browser at runtime, with
attribution; nothing is stored in the repo) and has an **Edit roads** mode (drag nodes and vertices, save back to `config/site.geojson`) and a **Trigger event** panel that injects any
fault from the list below at the current sim time. Without `live`, serve the repo root with
`python -m http.server` and the viewer replays `out/*.jsonl` instead. The road graph is hand-drawn
and invented, so it will not line up exactly with roads on the basemap.

## Using it on another site

```bash
python -m haulsim new-site -31.95 115.86 --out config/my_site.geojson   # starter network at any lat/lon
python -m haulsim live config/scenario_baseline.yaml --site config/my_site.geojson
```

In the viewer, **Go to** jumps the map to a lat/lon, and **Edit site** lets you zoom (wheel) and pan,
place nodes (towers, pit faces, crusher, dump, workshop, junctions, ramps, gate points), draw roads between
nodes, set a road's speed, grade, one-way, single-lane and gate id (a gate id adds a boom gate), and
delete things. **Save & restart** validates the site and rewrites the file. **Trucks** sets the fleet size
for the running session (it is not written back to the scenario YAML). Saving is rejected until the
site has at least a workshop, crusher, dump and pit face, all connected by roads.

## Scenarios

Scenario YAML fields (all optional, see `haulsim/config.py` for the full list): `seed`,
`duration_s`, `speed`, `trucks`, `site`, `output`, `heartbeat_timeout_s`, `exclusion_zones`,
`faults`. Fault types: `tower_down`, `latency_spike` (`value_ms`), `packet_loss` (`value_pct`),
`gate_stuck_closed`, `gate_stuck_open`, `heartbeat_drop` (target a truck, e.g. `HT-02`),
`crusher_full`. Each fault logs a start and an end event and is reversible.

* `scenario_baseline.yaml`: no faults; trucks loop face → crusher/dump → face.
* `scenario_tower_failure.yaml`: TWR-02 down (trucks safe-stop, then recover), a latency spike on
  TWR-01, and GATE-01 stuck closed with no alternative route.

## Fictional demo site

The default scenarios use a fully invented site, "Salt Lake Pit": `config/fictional_site.geojson` (roads, ramp,
crusher, dump, workshop, gates, six towers) and `config/fictional_site.png` (a procedurally drawn picture of it).
It is placed at latitude 0, longitude 0 so it cannot be confused with a real place, and the viewer shows the
picture as the "Site image" basemap. Nothing in it comes from real imagery or any real operator. Regenerate it
with `python tools/make_fictional_site.py` (needs `pip install pillow numpy`; these are not project
dependencies). The picture and the roads are drawn from the same polylines, so they always line up.

## Layout

See `docs/architecture.md` (design), `docs/register_maps.md` (device points), `tools/draw_graph.md`
(editing the road graph). `haulsim/sim.py` (the world and run loop) is the one module beyond the
brief's layout.

## Limits

Trucks follow the graph at a speed set by edge limit, grade, load and small seeded noise; there is
no vehicle dynamics. `FAULT` and `MAINTENANCE` states exist but nothing triggers them yet. Basemap
tiles are not bundled: load them at runtime from a provider whose terms allow it, with attribution.
