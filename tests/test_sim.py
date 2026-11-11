import itertools
import json

import pytest
import yaml

from haulsim.models import TruckState as S
from haulsim.sim import run_scenario
from haulsim.trucks import TRANSITIONS, Truck


def of(events, type_):
    return [e for e in events if e["type"] == type_]


def test_transition_table_matches_state_machine():
    chain = [S.IDLE, S.TRAVEL_TO_FACE, S.QUEUE, S.LOADING, S.TRAVEL_LOADED, S.QUEUE,
             S.DUMPING, S.TRAVEL_EMPTY, S.QUEUE]
    for a, b in itertools.pairwise(chain):
        assert b in TRANSITIONS[a]
    assert S.LOADING not in TRANSITIONS[S.IDLE]


def test_illegal_transition_raises():
    class Sim:
        def emit(self, *a): ...
    with pytest.raises(RuntimeError):
        Truck("HT-99", "WS-01", 1).set_state(S.LOADING, Sim())


def test_baseline_trucks_complete_loops_without_safe_stops(run):
    ev = run("scenario_baseline.yaml")
    assert len(of(ev, "dump")) >= 4
    assert {e["data"]["node"] for e in of(ev, "dump")} == {"CRUSHER-01", "DMP-01"}
    assert not of(ev, "safe_stop")
    assert len(of(ev, "dispatch")) >= 8
    seen = {e["data"]["to"] for e in of(ev, "state_change") if e["source"] == "HT-01"}
    assert {"LOADING", "TRAVEL_LOADED", "DUMPING", "TRAVEL_EMPTY"} <= seen


def test_same_seed_is_byte_identical(run, tmp_path):
    run("scenario_tower_failure.yaml", "a")
    run("scenario_tower_failure.yaml", "b")
    assert (tmp_path / "a.jsonl").read_bytes() == (tmp_path / "b.jsonl").read_bytes()
    run("scenario_tower_failure.yaml", "c", seed=7)
    assert (tmp_path / "a.jsonl").read_bytes() != (tmp_path / "c.jsonl").read_bytes()


def test_tower_failure_safe_stops_and_recovers(run):
    ev = run("scenario_tower_failure.yaml")
    inj = next(e for e in of(ev, "fault_injected") if e["data"]["fault_type"] == "tower_down")
    clr = next(e for e in of(ev, "fault_cleared") if e["data"]["fault_type"] == "tower_down")
    stops = [e for e in of(ev, "safe_stop") if inj["ts"] < e["ts"] < clr["ts"]]
    assert stops and all(e["data"]["reason"] == "heartbeat_lost" for e in stops)
    for s in stops:
        back = [e for e in of(ev, "state_change") if e["source"] == s["source"]
                and e["data"].get("reason") == "recovered" and e["ts"] >= clr["ts"]]
        assert back
    assert len(of(ev, "fault_injected")) == len(of(ev, "fault_cleared")) == 3


def test_closed_gate_with_no_alternative_stops_trucks(run):
    ev = run("scenario_tower_failure.yaml")
    assert any(e["data"]["reason"] == "gate_blocked" for e in of(ev, "safe_stop"))


def test_exclusion_zone_stops_truck(tmp_path):
    from .conftest import FIX, SITE
    sc = yaml.safe_load((FIX / "scenario_baseline.yaml").read_text())
    sc["site"] = str(SITE)
    sc["duration_s"] = 400
    # box around the R7 hairpin of the ramp, which every truck drives through
    sc["exclusion_zones"] = [{"id": "Z", "polygon": [[-29.0812, 122.4200], [-29.0812, 122.4215],
                                                      [-29.0825, 122.4215], [-29.0825, 122.4200]],
                               "active_until": 100000}]
    p = tmp_path / "zone.yaml"
    p.write_text(yaml.safe_dump(sc))
    out = tmp_path / "z.jsonl"
    run_scenario(p, out=out, stdout=False)
    ev = [json.loads(line) for line in out.read_text().splitlines()]
    assert any(e["data"]["reason"] == "exclusion_zone" for e in of(ev, "safe_stop"))


def test_live_manual_fault(tmp_path):
    from haulsim.config import load_scenario
    from haulsim.graph import load_graph
    from haulsim.live import Live

    from .conftest import FIX, SITE

    sc = load_scenario(FIX / "scenario_baseline.yaml")
    live = Live(sc, load_graph(SITE))
    assert "TWR-01" in live.info()["faults"]["tower_down"]
    for _ in range(5):
        live.sim.step()
        live.clock.ticks += 1
    live.inject({"type": "tower_down", "target": "TWR-01", "duration": 3})
    for _ in range(6):
        live.sim.step()
        live.clock.ticks += 1
    kinds = [e["type"] for e in live.events if e["source"] == "TWR-01"]
    assert "fault_injected" in kinds and "fault_cleared" in kinds
    with pytest.raises(ValueError):
        live.inject({"type": "tower_down", "target": "GATE-01"})


def test_live_save_graph_restarts_and_validates(tmp_path):
    import shutil

    from haulsim.config import load_scenario
    from haulsim.graph import GraphError, load_graph
    from haulsim.live import Live

    from .conftest import FIX, SITE

    site = tmp_path / "site.geojson"
    shutil.copy(SITE, site)
    sc = load_scenario(FIX / "scenario_baseline.yaml")
    live = Live(sc, load_graph(site), site_path=site)
    live.sim.step()
    assert live.events
    data = json.loads(site.read_text())
    edge = next(f for f in data["features"] if f["properties"].get("id") == "E04")
    old_len = edge["properties"]["length_m"]
    edge["geometry"]["coordinates"].insert(1, [122.4215, -29.0770])  # drag a detour into the edge
    live.save_graph(data)
    assert live.epoch == 1 and not live.events
    assert load_graph(site).edges["E04"].length_m > old_len
    data["features"] = [f for f in data["features"] if f["properties"].get("id") != "WS-01"]
    with pytest.raises(GraphError):
        live.save_graph(data)
    assert live.epoch == 1  # a rejected save changes nothing


def test_live_pause_stops_stepping_and_resumes(tmp_path):
    import threading
    import time

    from haulsim.config import load_scenario
    from haulsim.graph import load_graph
    from haulsim.live import Live

    from .conftest import FIX, SITE

    sc = load_scenario(FIX / "scenario_baseline.yaml").model_copy(update={"speed": 200})
    live = Live(sc, load_graph(SITE))
    threading.Thread(target=live.run, daemon=True).start()
    time.sleep(0.3)
    live.set_paused(True)
    time.sleep(0.1)
    n = len(live.events)
    time.sleep(0.3)
    assert len(live.events) == n > 0
    live.set_paused(False)
    time.sleep(0.3)
    assert len(live.events) > n


def test_starter_site_is_valid_and_runs(tmp_path):
    from haulsim.config import load_scenario
    from haulsim.graph import RoadGraph, parse_geojson
    from haulsim.live import Live
    from haulsim.newsite import starter

    from .conftest import FIX

    data = starter(-31.95, 115.86)  # anywhere on the map
    graph = RoadGraph(*parse_geojson(data))

    sc = load_scenario(FIX / "scenario_baseline.yaml")
    live = Live(sc, graph, site_path=tmp_path / "x.geojson")
    for _ in range(200):
        live.sim.step()
        live.clock.ticks += 1
    assert any(e["type"] == "state_change" and e["data"].get("to") == "LOADING" for e in live.events)
    live.set_trucks(2)
    assert live.epoch == 1 and live.sc.trucks == 2
    with pytest.raises(ValueError):
        live.set_trucks(0)


def test_live_event_buffer_is_bounded_and_indices_stay_absolute():
    from haulsim.config import load_scenario
    from haulsim.graph import load_graph
    from haulsim.live import Live

    from .conftest import FIX, SITE

    sc = load_scenario(FIX / "scenario_baseline.yaml")
    live = Live(sc, load_graph(SITE))
    live.MAX_EVENTS = 200
    for _ in range(300):
        live.sim.step()
        live.clock.ticks += 1
        live._trim()
        assert len(live.events) <= 200 + 40  # one tick adds a few dozen events at most
    assert live.base > 0
    assert live.base + len(live.events) > 200  # indices stay absolute
