"""Fault scheduler: applies and clears faults on their targets, logging both."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from .models import ATTACK_TYPES, LABEL_ONLY_ATTACKS, Fault


class FaultScheduler:
    """Targets are anything with apply_fault/clear_fault (devices, trucks)."""

    def __init__(self, faults: list[Fault], targets: dict[str, Any],
                 emit: Callable[[str, str, dict], None]):
        for f in faults:
            if f.target not in targets:
                raise ValueError(f"fault {f.id}: unknown target {f.target}")
        self.pending = sorted(faults, key=lambda f: (f.at, f.id))
        self.active: list[Fault] = []
        self.targets, self.emit = targets, emit

    def add(self, f: Fault) -> None:
        """Schedule a fault at runtime (manual trigger). Raises ValueError if target or type is invalid."""
        if f.target not in self.targets:
            raise ValueError(f"unknown target {f.target}")
        if f.type.value not in LABEL_ONLY_ATTACKS:
            self.targets[f.target].apply_fault(f)  # raises if the target cannot take this fault type
            self.targets[f.target].clear_fault(f)
        self.pending = sorted([*self.pending, f], key=lambda x: (x.at, x.id))

    def _data(self, f: Fault) -> dict:
        if f.type.value in ATTACK_TYPES:
            d = {"attack_id": f.id, "attack_type": f.type.value, "target": f.target}
        else:
            d = {"fault_id": f.id, "fault_type": f.type.value, "target": f.target}
        d.update({k: v for k, v in (("value_ms", f.value_ms), ("value_pct", f.value_pct)) if v is not None})
        return d

    def tick(self, now: float) -> None:
        for f in [f for f in self.active if f.duration is not None and now >= f.at + f.duration]:
            self.clear(f)
        while self.pending and self.pending[0].at <= now:
            f = self.pending.pop(0)
            if f.type.value not in LABEL_ONLY_ATTACKS:
                self.targets[f.target].apply_fault(f)
            self.active.append(f)
            self.emit("attack_injected" if f.type.value in ATTACK_TYPES else "fault_injected", f.target, self._data(f))

    def clear(self, f: Fault) -> None:
        if f.type.value not in LABEL_ONLY_ATTACKS:
            self.targets[f.target].clear_fault(f)
        self.active.remove(f)
        self.emit("attack_cleared" if f.type.value in ATTACK_TYPES else "fault_cleared", f.target, self._data(f))
