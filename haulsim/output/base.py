"""Output adapter interface. MQTT / Modbus adapters (phase 2) implement the same two methods."""

from __future__ import annotations

from abc import ABC, abstractmethod

from ..models import Event


class OutputAdapter(ABC):
    @abstractmethod
    def emit(self, event: Event) -> None: ...

    def close(self) -> None:
        pass
