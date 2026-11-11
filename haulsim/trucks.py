"""Autonomous haul truck: route following, state machine and safe-stop rules."""

from __future__ import annotations

import math
import random
from typing import TYPE_CHECKING

from .models import Edge, Fault
from .models import TruckState as S

if TYPE_CHECKING:
    from .sim import Simulation

MOVING = (S.TRAVEL_TO_FACE, S.TRAVEL_LOADED, S.TRAVEL_EMPTY)

TRANSITIONS: dict[S, set[S]] = {
    S.IDLE: {S.TRAVEL_TO_FACE, S.MAINTENANCE},
    S.TRAVEL_TO_FACE: {S.QUEUE, S.STOPPED_SAFE, S.FAULT},
    S.QUEUE: {S.LOADING, S.DUMPING, S.FAULT},
    S.LOADING: {S.TRAVEL_LOADED, S.FAULT},
    S.TRAVEL_LOADED: {S.QUEUE, S.STOPPED_SAFE, S.FAULT},
    S.DUMPING: {S.TRAVEL_EMPTY, S.FAULT},
    S.TRAVEL_EMPTY: {S.QUEUE, S.STOPPED_SAFE, S.FAULT},
    S.STOPPED_SAFE: {S.TRAVEL_TO_FACE, S.TRAVEL_LOADED, S.TRAVEL_EMPTY, S.FAULT},
    S.FAULT: {S.IDLE},
    S.MAINTENANCE: {S.IDLE},
}


class Truck:
    def __init__(self, truck_id: str, start_node: str, seed: int):
        self.id = truck_id
        self.rng = random.Random(f"{seed}:{truck_id}")
        self.state = S.IDLE
        self.node = start_node  # last node visited
        self.edge: Edge | None = None  # set while travelling from `node` towards path[0]
        self.forward = True
        self.s = 0.0
        self.path: list[str] = []  # remaining nodes to visit
        self.target: str | None = None
        self.face: str | None = None
        self.payload_t = 0.0
        self.timer = 0.0
        self.speed_kmh = 0.0
        self.heading = 0.0
        self.hb_seq = 0
        self.last_ack = 0.0
        self.serving_tower: str | None = None
        self.faults: dict[str, Fault] = {}
        self.spoof: dict | None = None  # telemetry frozen by a telemetry_spoof attack
        self.prior: S | None = None
        self.stop_reason: str | None = None
        self.loops = 0

    # -- faults (heartbeat_drop is the only truck-level fault) --
    def apply_fault(self, fault: Fault) -> None:
        if fault.type.value not in ("heartbeat_drop", "telemetry_spoof"):
            raise ValueError(f"{self.id} does not support fault {fault.type.value}")
        self.faults[fault.id] = fault

    def clear_fault(self, fault: Fault) -> None:
        self.faults.pop(fault.id, None)
        if not any(f.type.value == "telemetry_spoof" for f in self.faults.values()):
            self.spoof = None

    # -- helpers --
    def position(self, sim: Simulation) -> tuple[float, float]:
        if self.edge is None:
            return sim.graph.latlon(self.node)
        lat, lon, self.heading = sim.graph.position(self.edge.id, self.s, self.forward)
        return lat, lon

    def set_state(self, new: S, sim: Simulation, **extra) -> None:
        if new not in TRANSITIONS[self.state]:
            raise RuntimeError(f"{self.id}: illegal transition {self.state.value} -> {new.value}")
        sim.emit("state_change", self.id, {"from": self.state.value, "to": new.value, **extra})
        self.state = new

    def _speed_kmh(self, sim: Simulation) -> float:
        assert self.edge is not None
        v = self.edge.speed_limit_kmh
        if self.edge.grade_pct:
            v *= max(0.4, 1 - 0.015 * abs(self.edge.grade_pct))
        if self.payload_t > 0:
            v *= sim.p.loaded_factor
        return v * max(0.5, 1 + self.rng.gauss(0, 0.03))

    # -- per-tick behaviour --
    def tick(self, now: float, dt: float, sim: Simulation) -> None:
        tower = sim.serving_tower(self)
        self.serving_tower = tower.device_id if tower else None
        self.hb_seq += 1
        if tower and not self.faults and tower.deliver_heartbeat():
            self.last_ack = now

        if self.state in MOVING or self.state is S.STOPPED_SAFE:
            reason = self._stop_reason(now, sim)
            if self.state is S.STOPPED_SAFE:
                if reason is None:
                    self.set_state(self.prior, sim, reason="recovered", cleared=self.stop_reason)
                    self.stop_reason = None
                self.speed_kmh = 0.0
                if self.state is S.STOPPED_SAFE:
                    return
            elif reason is not None:
                self.prior, self.stop_reason = self.state, reason
                self.set_state(S.STOPPED_SAFE, sim, reason=reason)
                sim.emit("safe_stop", self.id, {"reason": reason, "edge_id": self.edge and self.edge.id,
                                                "serving_tower": self.serving_tower})
                self.speed_kmh = 0.0
                return
            self._move(dt, sim)
        elif self.state is S.QUEUE:
            self._try_start(sim)
        elif self.state in (S.LOADING, S.DUMPING):
            self.timer -= dt
            if self.timer <= 0:
                self._finish(sim)
        else:
            self.speed_kmh = 0.0

    def _stop_reason(self, now: float, sim: Simulation) -> str | None:
        if now - self.last_ack > sim.p.heartbeat_timeout_s:
            return "heartbeat_lost"
        if sim.in_exclusion_zone(*self.position(sim), now):
            return "exclusion_zone"
        if self.edge is not None:
            return "min_gap" if sim.leader_gap(self) < sim.p.min_gap_m * 0.5 else None   # emergency stop; normal following slows the truck first
        if self.path:
            edge, _ = sim.graph.edge_between(self.node, self.path[0])
            gate = sim.gate_for(edge)
            if gate and gate.blocked_by_fault():
                alt = sim.dispatcher.route(self.node, self.target)
                if alt:
                    self.path = alt[1:]
                    sim.emit("dispatch", "dispatcher", {"truck_id": self.id, "kind": "reroute",
                                                        "reason": f"{gate.device_id} blocked",
                                                        "path": alt})
                    return None
                return "gate_blocked"
        return None

    def _move(self, dt: float, sim: Simulation) -> None:
        if self.edge is None:
            if not self.path:
                return self._arrive(sim)
            edge, fwd = sim.graph.edge_between(self.node, self.path[0])
            if not sim.can_enter(self, edge, fwd):
                self.speed_kmh = 0.0
                return
            self.edge, self.forward, self.s = edge, fwd, 0.0
            sim.occupancy[edge.id].append(self)
            if len(self.path) == 1:
                sim.queue_join(self.path[0], self)
        v = self._speed_kmh(sim)
        gap = sim.leader_gap(self)
        if gap != math.inf:  # time-gap following: slow so that the gap stays at min_gap + speed * headway
            v = min(v, max(0.0, (gap - sim.p.min_gap_m) / sim.p.headway_s) * 3.6)
        stop_s = sim.queue_stop_s(self) if len(self.path) == 1 else math.inf
        if stop_s < self.edge.length_m:  # a busy bay ahead: brake (0.8 m/s2) to the queue slot
            v = min(v, math.sqrt(2 * 0.8 * max(0.0, stop_s - self.s)) * 3.6)
        self.speed_kmh = v
        self.s = min(self.s + v / 3.6 * dt, stop_s) if stop_s < self.edge.length_m else self.s + v / 3.6 * dt
        if self.s >= self.edge.length_m:
            sim.occupancy[self.edge.id].remove(self)
            self.node = self.path.pop(0)
            self.edge, self.s = None, 0.0
            if not self.path:
                self._arrive(sim)

    def _arrive(self, sim: Simulation) -> None:
        self.speed_kmh = 0.0
        self.set_state(S.QUEUE, sim, node=self.node)

    def _try_start(self, sim: Simulation) -> None:
        if sim.bays.get(self.node):  # bay busy
            return
        if self.payload_t == 0:
            sim.bays[self.node] = self.id
            sim.queue_leave(self.node, self)
            self.timer = sim.p.load_time_s
            self.set_state(S.LOADING, sim, node=self.node)
        elif sim.accepts_dump(self.node, self.payload_t):
            sim.bays[self.node] = self.id
            sim.queue_leave(self.node, self)
            self.timer = sim.p.dump_time_s
            self.set_state(S.DUMPING, sim, node=self.node)

    def _finish(self, sim: Simulation) -> None:
        sim.bays[self.node] = None
        if self.state is S.LOADING:
            self.payload_t = sim.p.payload_t
            sim.dispatcher.release_face(self)
            self.set_state(S.TRAVEL_LOADED, sim, payload_t=self.payload_t)
            sim.dispatcher.send_to_destination(self)
        else:
            sim.record_dump(self.node, self.payload_t, self.id)
            self.payload_t = 0.0
            self.loops += 1
            self.set_state(S.TRAVEL_EMPTY, sim, loops=self.loops)
            sim.dispatcher.send_to_face(self)
