"""Greedy dispatcher: nearest free face, shortest path by length, reroute around dead gates."""

from __future__ import annotations

from collections import defaultdict
from typing import TYPE_CHECKING

from .models import NodeType, TruckState

if TYPE_CHECKING:
    from .sim import Simulation
    from .trucks import Truck


class Dispatcher:
    def __init__(self, sim: Simulation):
        self.sim = sim
        self.assigned: dict[str, int] = defaultdict(int)  # face -> trucks heading there / loading
        self.faces = sorted(n.id for n in sim.graph.nodes.values() if n.type is NodeType.pit_face)

    def blocked_edges(self) -> set[str]:
        return {e.id for e in self.sim.graph.edges.values()
                if (g := self.sim.gate_for(e)) and g.blocked_by_fault()}

    def route(self, src: str, dst: str) -> list[str] | None:
        return self.sim.graph.route(src, dst, self.blocked_edges())

    def _go(self, truck: Truck, kind: str, dst: str) -> None:
        graph = self.sim.graph
        # If every route is blocked, take the plain shortest path; the truck will safe-stop at the gate.
        path = self.route(truck.node, dst) or graph.route(truck.node, dst)
        truck.target, truck.path = dst, path[1:]
        self.sim.emit("dispatch", "dispatcher", {
            "truck_id": truck.id, "kind": kind, "from": truck.node, "to": dst,
            "distance_m": round(graph.path_length(path)), "path": path})

    def send_to_face(self, truck: Truck) -> None:
        def key(f: str) -> tuple[int, float]:
            p = self.route(truck.node, f) or self.sim.graph.route(truck.node, f)
            return self.assigned[f], self.sim.graph.path_length(p)
        face = min(self.faces, key=key)  # free faces first, then nearest; ties broken by id order
        self.assigned[face] += 1
        truck.face = face
        self._go(truck, "face", face)

    def release_face(self, truck: Truck) -> None:
        self.assigned[truck.face] -= 1

    def send_to_destination(self, truck: Truck) -> None:
        graph = self.sim.graph
        ore = graph.nodes[truck.face].material != "waste"
        want = NodeType.crusher if ore else NodeType.dump
        cands = sorted(n.id for n in graph.nodes.values() if n.type is want)
        dst = min(cands, key=lambda d: graph.path_length(self.route(truck.node, d) or graph.route(truck.node, d)))
        self._go(truck, "destination", dst)

    def tick(self, now: float) -> None:
        for i, t in enumerate(self.sim.trucks):  # trucks are in id order
            if t.state is TruckState.IDLE and now >= i * self.sim.p.dispatch_stagger_s:
                t.set_state(TruckState.TRAVEL_TO_FACE, self.sim)
                self.send_to_face(t)
