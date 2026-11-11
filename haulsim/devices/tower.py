"""Comms tower emulator: bounded random-walk health metrics and heartbeat delivery."""

from __future__ import annotations

import random
from typing import Any, ClassVar

from .base import BaseDevice


class CommsTower(BaseDevice):
    SUPPORTED_FAULTS = frozenset({"tower_down", "latency_spike", "packet_loss"})
    # metric: (start, low, high, step)
    WALKS: ClassVar[dict[str, tuple[float, ...]]] = {"latency_ms": (45, 20, 120, 4.0), "packet_loss_pct": (0.3, 0.0, 2.0, 0.1),
             "cpu_pct": (30, 10, 70, 2.0), "mem_pct": (40, 25, 75, 0.5)}

    def __init__(self, device_id: str, lat: float, lon: float, range_m: float,
                 seed: int, latency_limit_ms: float = 500.0):
        super().__init__(device_id)
        self.lat, self.lon, self.range_m = lat, lon, range_m
        self.latency_limit_ms = latency_limit_ms
        self._walk_rng = random.Random(f"{seed}:{device_id}:walk")
        self._hb_rng = random.Random(f"{seed}:{device_id}:hb")
        self._base = {k: v[0] for k, v in self.WALKS.items()}
        self.connected_trucks = 0
        self.status = "up"  # up | degraded | down
        self.latency_ms = self._base["latency_ms"]
        self.packet_loss_pct = self._base["packet_loss_pct"]
        self.cpu_pct = self._base["cpu_pct"]
        self.mem_pct = self._base["mem_pct"]

    def tick(self, now: float, dt: float) -> None:
        self.now = now
        for k, (_, lo, hi, step) in self.WALKS.items():
            self._base[k] = min(hi, max(lo, self._base[k] + self._walk_rng.gauss(0, step)))
        if self.has_fault("tower_down"):
            self.latency_ms = self.packet_loss_pct = self.cpu_pct = 0.0
            self.mem_pct = self._base["mem_pct"]
            self._change("status", "down")
            return
        self.latency_ms = self._base["latency_ms"] + self.fault_max("latency_spike", "value_ms")
        self.packet_loss_pct = max(self._base["packet_loss_pct"],
                                   self.fault_max("packet_loss", "value_pct"))
        self.cpu_pct, self.mem_pct = self._base["cpu_pct"], self._base["mem_pct"]
        bad = self.latency_ms > self.latency_limit_ms or self.packet_loss_pct > 10
        self._change("status", "degraded" if bad else "up")

    def deliver_heartbeat(self) -> bool:
        """One truck heartbeat through this tower: lost if down, too slow, or dropped."""
        if self.status == "down" or self.latency_ms > self.latency_limit_ms:
            return False
        return self._hb_rng.random() * 100 >= self.packet_loss_pct

    def handle_command(self, name: str, value: Any = None) -> bool:
        return False  # no writable points in phase 1

    def snapshot(self) -> dict:
        return {"status": self.status, "latency_ms": round(self.latency_ms, 1),
                "packet_loss_pct": round(self.packet_loss_pct, 2),
                "cpu_pct": round(self.cpu_pct, 1), "mem_pct": round(self.mem_pct, 1),
                "connected_trucks": self.connected_trucks}
