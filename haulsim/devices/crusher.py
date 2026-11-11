"""Crusher bin emulator."""

from __future__ import annotations

from typing import Any

from .base import BaseDevice


class CrusherBin(BaseDevice):
    SUPPORTED_FAULTS = frozenset({"crusher_full"})

    def __init__(self, device_id: str, capacity_t: float = 600.0, processing_tph: float = 1800.0,
                 high_level_pct: float = 85.0):
        super().__init__(device_id)
        self.capacity_t, self.processing_tph, self.high_level_pct = capacity_t, processing_tph, high_level_pct
        self.level_t = 0.0
        self.running = True  # processing enable (command start/stop)
        self.status = "idle"  # idle | running | full
        self.high_level_alarm = False

    @property
    def level_pct(self) -> float:
        return 100.0 if self.has_fault("crusher_full") else 100.0 * self.level_t / self.capacity_t

    def can_accept(self, tonnes: float) -> bool:
        return not self.has_fault("crusher_full") and self.level_t + tonnes <= self.capacity_t

    def add(self, tonnes: float) -> None:
        self.level_t = min(self.capacity_t, self.level_t + tonnes)

    def handle_command(self, name: str, value: Any = None) -> bool:
        if name in ("start", "stop"):
            self.running = name == "start"
            return True
        return False

    def tick(self, now: float, dt: float) -> None:
        self.now = now
        if self.running:
            self.level_t = max(0.0, self.level_t - self.processing_tph / 3600.0 * dt)
        pct = self.level_pct
        self._change("status", "full" if pct >= 100 else "running" if self.level_t > 0 and self.running else "idle")
        alarm = pct >= self.high_level_pct
        if alarm != self.high_level_alarm:
            self.high_level_alarm = alarm
            self.emit("alarm", {"alarm": "high_level", "active": alarm, "level_pct": round(pct, 1)})

    def snapshot(self) -> dict:
        return {"level_pct": round(self.level_pct, 1), "status": self.status,
                "high_level_alarm": int(self.high_level_alarm),
                "dump_permitted": int(self.can_accept(1.0)), "running": int(self.running)}
