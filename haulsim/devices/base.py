"""Device interface and a small base class shared by the emulators."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, Protocol

from ..models import Fault


class Device(Protocol):
    device_id: str

    def tick(self, now: float, dt: float) -> None: ...
    def snapshot(self) -> dict: ...  # flat, register-like (see docs/register_maps.md)
    def handle_command(self, name: str, value: Any = None) -> bool: ...
    def apply_fault(self, fault: Fault) -> None: ...
    def clear_fault(self, fault: Fault) -> None: ...


class BaseDevice:
    SUPPORTED_FAULTS: frozenset[str] = frozenset()

    def __init__(self, device_id: str):
        self.device_id = device_id
        self.faults: dict[str, Fault] = {}
        # Wired by the simulation: emit(event_type, data). No-op when run standalone.
        self.emit: Callable[[str, dict], None] = lambda _t, _d: None
        self.now = 0.0

    def apply_fault(self, fault: Fault) -> None:
        if fault.type.value not in self.SUPPORTED_FAULTS:
            raise ValueError(f"{self.device_id} does not support fault {fault.type.value}")
        self.faults[fault.id] = fault

    def clear_fault(self, fault: Fault) -> None:
        self.faults.pop(fault.id, None)

    def has_fault(self, kind: str) -> bool:
        return any(f.type.value == kind for f in self.faults.values())

    def fault_max(self, kind: str, attr: str) -> float:
        return max((getattr(f, attr) or 0.0 for f in self.faults.values() if f.type.value == kind),
                   default=0.0)

    def _change(self, attr: str, new: Any) -> None:
        old = getattr(self, attr)
        if old != new:
            setattr(self, attr, new)
            self.emit("state_change", {"field": attr, "from": old, "to": new})
