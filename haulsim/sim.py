"""Simulation world: wires graph, devices, trucks, dispatcher, faults and output together."""

from __future__ import annotations

import math
from collections import defaultdict
from pathlib import Path

from .clock import SimClock
from .config import Scenario, load_scenario
from .devices.crusher import CrusherBin
from .devices.gate import BoomGate
from .devices.tower import CommsTower
from .dispatcher import Dispatcher
from .faults import FaultScheduler
from .graph import RoadGraph, load_graph, point_in_polygon
from .models import Edge, Event, NodeType
from .output.base import OutputAdapter
from .output.jsonl import JsonlAdapter
from .trucks import Truck


class Simulation:
    def __init__(self, sc: Scenario, graph: RoadGraph, adapter: OutputAdapter, clock: SimClock,
                 bridge=None):
        self.p, self.graph, self.adapter, self.clock = sc, graph, adapter, clock
        self.bridge = bridge  # optional Modbus field-bus bridge (haulsim/output/modbus.py); None leaves the run untouched
        self.now = 0.0
        nodes = graph.nodes.values()

        gate_ids = sorted({e.gate_id for e in graph.edges.values() if e.gate_id})
        self.gates = {g: BoomGate(g, sc.gate_transition_s, sc.gate_hold_open_s) for g in gate_ids}
        self.towers = {n.id: CommsTower(n.id, n.lat, n.lon, n.range_m or sc.tower_range_m,
                                        sc.seed, sc.latency_limit_ms)
                       for n in sorted(nodes, key=lambda n: n.id) if n.type is NodeType.tower}
        self.crushers = {n.id: CrusherBin(n.id, sc.crusher_capacity_t, sc.crusher_tph,
                                          sc.crusher_high_level_pct)
                         for n in sorted(nodes, key=lambda n: n.id) if n.type is NodeType.crusher}
        self.devices = [*self.gates.values(), *self.towers.values(), *self.crushers.values()]
        for d in self.devices:
            d.emit = lambda t, data, d=d: self.emit(t, d.device_id, data)

        start = next(n.id for n in sorted(nodes, key=lambda n: n.id) if n.type is NodeType.workshop)
        self.trucks = [Truck(f"HT-{i:02d}", start, sc.seed) for i in range(1, sc.trucks + 1)]
        self.occupancy: dict[str, list[Truck]] = defaultdict(list)
        self.bays: dict[str, str | None] = {}
        self.node_queue: dict[str, list[str]] = defaultdict(list)  # trucks heading for a node, in arrival order
        self.gate_requests: set[str] = set()
        self.dispatcher = Dispatcher(self)
        targets = {**{d.device_id: d for d in self.devices}, **{t.id: t for t in self.trucks}}
        self.faults = FaultScheduler([*sc.faults, *sc.attacks], targets, self.emit)
        if bridge:
            bridge.attach(self)

    # -- services used by trucks / dispatcher --
    def emit(self, type_: str, source: str, data: dict) -> None:
        self.adapter.emit(Event(ts=self.clock.iso(self.now), type=type_, source=source, data=data))

    def gate_for(self, edge: Edge) -> BoomGate | None:
        return self.gates.get(edge.gate_id) if edge.gate_id else None

    def serving_tower(self, truck: Truck) -> CommsTower | None:
        pos = truck.position(self)
        best, best_d = None, math.inf
        for tw in self.towers.values():  # dict order is sorted by id, so ties are deterministic
            if tw.status == "down":
                continue
            d = _dist_m(pos, (tw.lat, tw.lon))
            if d <= tw.range_m and d < best_d:
                best, best_d = tw, d
        return best

    def in_exclusion_zone(self, lat: float, lon: float, now: float) -> bool:
        return any(z.active_from <= now and (z.active_until is None or now < z.active_until)
                   and point_in_polygon((lat, lon), z.polygon) for z in self.p.exclusion_zones)

    def leader_gap(self, truck: Truck, lookahead: float = 300.0) -> float:
        """Distance to the nearest obstacle ahead: a truck on this edge or the next edges of its path, or a truck
        standing at a node on the way (loading, dumping, queueing or waiting to enter a road). inf if none."""
        best = min((t.s - truck.s for t in self.occupancy[truck.edge.id]
                    if t is not truck and t.forward == truck.forward and t.s > truck.s), default=math.inf)
        d, nodes = truck.edge.length_m - truck.s, truck.path[:3]
        for k, node in enumerate(nodes):
            if d > lookahead:
                break
            if any(t is not truck and t.edge is None and t.node == node and t.speed_kmh == 0 and t.state.value != "IDLE"
                   and not (t.path and self.graph.edge_between(node, t.path[0])[0].id == truck.edge.id) for t in self.trucks):
                best = min(best, d)  # (a truck waiting to enter the very road this one is on is waiting for it, so it is not an obstacle)
            if k + 1 < len(nodes):
                edge, fwd = self.graph.edge_between(node, nodes[k + 1])
                best = min([best, *(d + t.s for t in self.occupancy[edge.id] if t.forward == fwd)])
                d += edge.length_m
        return best

    def queue_join(self, node: str, truck: Truck) -> None:
        if truck.id not in self.node_queue[node]:
            self.node_queue[node].append(truck.id)

    def queue_leave(self, node: str, truck: Truck) -> None:
        if truck.id in self.node_queue[node]:
            self.node_queue[node].remove(truck.id)

    def queue_stop_s(self, truck: Truck) -> float:
        """Where along its last edge a truck must stop: at the node if it is next in line, else a slot short of it."""
        q = self.node_queue[truck.path[0]]
        if truck.id not in q:
            return truck.edge.length_m
        slot = q.index(truck.id) + (1 if self.bays.get(truck.path[0]) else 0)
        return truck.edge.length_m if slot == 0 else max(0.0, truck.edge.length_m - slot * self.p.queue_gap_m)

    def can_enter(self, truck: Truck, edge: Edge, forward: bool) -> bool:
        gate = self.gate_for(edge)
        if gate:
            self.gate_requests.add(gate.device_id)
            if not gate.is_open:
                return False
        others = self.occupancy[edge.id]
        if edge.single_lane and others:
            return False
        if any(t.forward == forward and t.s < self.p.min_gap_m for t in others):
            return False
        # junction clearance: do not pull out while a truck on another road has just left this node (arriving trucks are
        # held back instead, see leader_gap, so a waiting truck never deadlocks with one approaching)
        for t in self.trucks:
            if t is truck or t.edge is None or (t.edge.id == edge.id and t.forward == forward):
                continue
            if (t.edge.from_ if t.forward else t.edge.to) == truck.node and t.s < self.p.min_gap_m:
                return False
        return True

    def accepts_dump(self, node: str, tonnes: float) -> bool:
        c = self.crushers.get(node)
        return c.can_accept(tonnes) if c else True

    def record_dump(self, node: str, tonnes: float, truck_id: str) -> None:
        if node in self.crushers:
            self.crushers[node].add(tonnes)
        self.emit("dump", truck_id, {"node": node, "payload_t": tonnes})

    # -- main loop --
    def step(self) -> None:
        now = self.now = self.clock.now
        dt = self.p.tick_s
        if self.bridge:
            self.bridge.apply_writes(self)  # queued Modbus writes take effect at the start of a tick
        self.faults.tick(now)
        for g in self.gates.values():
            g.vehicle_present = any(self.occupancy[e.id] for e in self.graph.edges.values()
                                    if e.gate_id == g.device_id)
            if g.device_id in self.gate_requests:
                g.handle_command("open")
        self.gate_requests = set()
        for d in self.devices:
            d.tick(now, dt)
        self.dispatcher.tick(now)
        for t in self.trucks:
            t.tick(now, dt, self)
        for tw in self.towers.values():
            tw.connected_trucks = sum(t.serving_tower == tw.device_id for t in self.trucks)
        self._periodic(now)
        if self.bridge:
            self.bridge.publish(self)  # registers show the state at the end of this tick

    def _periodic(self, now: float) -> None:
        if self.clock.ticks % max(1, round(self.p.telemetry_interval_s / self.p.tick_s)) == 0:
            for t in self.trucks:
                lat, lon = t.position(self)
                data = {
                    "truck_id": t.id, "lat": round(lat, 6), "lon": round(lon, 6),
                    "speed_kmh": round(t.speed_kmh, 1), "heading_deg": round(t.heading, 1),
                    "payload_t": t.payload_t, "state": t.state.value,
                    "edge_id": t.edge.id if t.edge else None, "heartbeat_seq": t.hb_seq,
                    "serving_tower": t.serving_tower}
                if any(f.type.value == "telemetry_spoof" for f in t.faults.values()):
                    if t.spoof is None:
                        t.spoof = data  # the attack replays what the truck reported when it began
                    data = {**t.spoof, "heartbeat_seq": t.hb_seq}
                self.emit("truck_telemetry", t.id, data)
        if self.clock.ticks % max(1, round(self.p.snapshot_interval_s / self.p.tick_s)) == 0:
            for d in self.devices:
                self.emit("device_snapshot", d.device_id, d.snapshot())

    def run(self) -> None:
        steps = int(self.p.duration_s / self.p.tick_s)
        for _ in range(steps + 1):
            self.step()
            self.clock.advance()


def _dist_m(a: tuple[float, float], b: tuple[float, float]) -> float:
    """Equirectangular distance; accurate enough at site scale."""
    k = 111_320.0
    return math.hypot((a[0] - b[0]) * k, (a[1] - b[1]) * k * math.cos(math.radians(a[0])))


def run_scenario(path: str | Path, out: str | Path | None = None, stdout: bool = True,
                 speed: float | None = None, seed: int | None = None,
                 duration_s: float | None = None, site: str | Path | None = None, bridge=None) -> Scenario:
    sc = load_scenario(path)
    update = {k: v for k, v in (("speed", speed), ("seed", seed), ("duration_s", duration_s),
                            ("site", str(site) if site else None))
              if v is not None}
    sc = sc.model_copy(update=update)
    out_path = Path(out) if out else Path(sc.output)
    graph = load_graph(sc.site_path())
    adapter = JsonlAdapter(out_path, stdout=stdout)
    try:
        Simulation(sc, graph, adapter, SimClock(sc.tick_s, sc.speed, sc.start_time), bridge=bridge).run()
    finally:
        adapter.close()
    return sc
