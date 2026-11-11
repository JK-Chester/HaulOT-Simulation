"""Simulation clock: fixed ticks, optional real-time pacing, pause."""

from __future__ import annotations

import time
from datetime import datetime, timedelta


class SimClock:
    def __init__(self, tick_s: float = 1.0, speed: float = 0.0,
                 start_time: str = "2026-01-01T00:00:00+00:00"):
        self.tick_s, self.speed = tick_s, speed  # speed: sim s per real s; 0 = unthrottled
        self.ticks = 0
        self.paused = False
        self._start = datetime.fromisoformat(start_time)
        self._t0 = time.monotonic()

    @property
    def now(self) -> float:
        return self.ticks * self.tick_s  # derived from the tick count so float drift cannot build

    def pause(self) -> None:
        self.paused = True

    def resume(self) -> None:
        self.paused = False
        self._t0 = time.monotonic() - self.now / self.speed if self.speed else self._t0

    def advance(self) -> None:
        """Move one tick forward (no-op while paused), then sleep to honour the speed."""
        if self.paused:
            return
        self.ticks += 1
        if self.speed > 0:
            delay = self._t0 + self.now / self.speed - time.monotonic()
            if delay > 0:
                time.sleep(delay)

    def iso(self, t: float | None = None) -> str:
        dt = self._start + timedelta(seconds=self.now if t is None else t)
        return dt.isoformat(timespec="milliseconds").replace("+00:00", "Z")
