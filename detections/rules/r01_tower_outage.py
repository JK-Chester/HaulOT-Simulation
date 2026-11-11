from __future__ import annotations

from .base import Rule


class TowerOutage(Rule):
    """R01 tower outage.

    Detects: a comms tower that has stopped serving (status `down`).
    Logic: a `state_change` on a `TWR-` source with field `status` and new value `down`, or a snapshot that
      reports `down` for a tower not already flagged. One alert per outage; re-arms when the tower reports
      anything other than `down`. `connected_trucks` falling to zero is added as evidence only, because trucks
      can legitimately be out of range of a healthy tower.
    Known false positives: planned maintenance that takes a tower down on purpose.
    Response: confirm the outage on the radio network, expect trucks in its coverage to safe-stop, and send
      maintenance or fail over to a neighbouring tower.
    """

    id = "R01"
    severity = "high"

    def __init__(self, profile):
        super().__init__(profile)
        self.down: set[str] = set()
        self.connected: dict[str, int] = {}

    def feed(self, e, t):
        src = e["source"]
        if not src.startswith("TWR-"):
            return []
        d = e["data"]
        if e["type"] == "device_snapshot":
            self.connected[src] = d.get("connected_trucks", 0)
            status = d.get("status")
        elif e["type"] == "state_change" and d.get("field") == "status":
            status = d.get("to")
        else:
            return []
        if status != "down":
            self.down.discard(src)
            return []
        if src in self.down:
            return []
        self.down.add(src)
        return [self.alert(t, src, f"{src} is down", connected_trucks=self.connected.get(src))]
