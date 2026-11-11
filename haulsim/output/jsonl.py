"""JSON Lines adapter: one event per line to a file and (optionally) stdout."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from ..models import Event
from .base import OutputAdapter


class JsonlAdapter(OutputAdapter):
    def __init__(self, path: str | Path | None, stdout: bool = True):
        self.stdout = stdout
        self._fh = None
        if path:
            Path(path).parent.mkdir(parents=True, exist_ok=True)
            self._fh = open(path, "w", encoding="utf-8", newline="\n")  # noqa: SIM115 - closed in close()

    def emit(self, event: Event) -> None:
        line = json.dumps(event.model_dump(), separators=(",", ":"))
        if self._fh:
            self._fh.write(line + "\n")
        if self.stdout:
            sys.stdout.write(line + "\n")

    def close(self) -> None:
        if self._fh:
            self._fh.close()
        if self.stdout:
            sys.stdout.flush()
