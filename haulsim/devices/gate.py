"""Boom gate emulator."""

from __future__ import annotations

from typing import Any, ClassVar

from .base import BaseDevice


class BoomGate(BaseDevice):
    SUPPORTED_FAULTS = frozenset({"gate_stuck_closed", "gate_stuck_open"})
    FAULT_CODES: ClassVar[dict[str, int]] = {"gate_stuck_closed": 1, "gate_stuck_open": 2}

    def __init__(self, device_id: str, transition_s: float = 4.0, hold_open_s: float = 10.0):
        super().__init__(device_id)
        self.transition_s, self.hold_open_s = transition_s, hold_open_s
        self.state = "closed"  # open | closed | opening | closing | fault
        self.position_pct = 0.0
        self.cmd_open = False
        self.vehicle_present = False  # interlock input: set by the simulation each tick
        self.fault_code = 0
        self._last_demand = -1e9

    @property
    def is_open(self) -> bool:
        return self.position_pct >= 100.0

    def blocked_by_fault(self) -> bool:
        """True when the gate is stuck closed: it will not open however long a truck waits."""
        return self.state == "fault" and self.position_pct < 100.0

    def handle_command(self, name: str, value: Any = None) -> bool:
        if self.state == "fault":
            return False
        if name == "open":
            self.cmd_open, self._last_demand = True, self.now
            return True
        if name == "close":
            if self.vehicle_present:  # interlock
                return False
            self.cmd_open = False
            return True
        return False

    def tick(self, now: float, dt: float) -> None:
        self.now = now
        stuck_closed, stuck_open = self.has_fault("gate_stuck_closed"), self.has_fault("gate_stuck_open")
        if stuck_closed or stuck_open:
            self.position_pct = 0.0 if stuck_closed else 100.0
            self.cmd_open = stuck_open
            self.fault_code = self.FAULT_CODES["gate_stuck_closed" if stuck_closed else "gate_stuck_open"]
            self._change("state", "fault")
            return
        self.fault_code = 0
        if self.vehicle_present:
            self._last_demand = now
        elif self.cmd_open and now - self._last_demand >= self.hold_open_s:
            self.cmd_open = False
        target = 100.0 if self.cmd_open else 0.0
        step = 100.0 * dt / self.transition_s
        if self.position_pct < target:
            self.position_pct = min(target, self.position_pct + step)
        elif self.position_pct > target:
            self.position_pct = max(target, self.position_pct - step)
        if self.position_pct == target:
            self._change("state", "open" if target else "closed")
        else:
            self._change("state", "opening" if self.position_pct < target else "closing")

    def snapshot(self) -> dict:
        return {"state": self.state, "position_pct": round(self.position_pct, 1),
                "cmd_open": int(self.cmd_open), "vehicle_present": int(self.vehicle_present),
                "fault_code": self.fault_code}
