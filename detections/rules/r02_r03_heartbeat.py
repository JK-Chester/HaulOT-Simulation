from __future__ import annotations

from collections import defaultdict, deque

from .base import Rule

WINDOW_S = 40.0


def _lost(e):
    return e["type"] == "safe_stop" and e["data"].get("reason") == "heartbeat_lost"


class HeartbeatCluster(Rule):
    """R02 heartbeat loss cluster.

    Detects: several trucks losing their heartbeat through the same tower within a short window, which points at the
      tower or its radio path rather than at any one truck.
    Logic: `safe_stop` events with reason `heartbeat_lost`, grouped by `serving_tower`. Two or more distinct trucks
      within 40 s raise one alert; it re-arms after 120 s without a further stop on that tower.
    Known false positives: trucks leaving coverage together at a coverage edge, and a tower brought down for
      planned work.
    Response: check the named tower's status and link quality, and expect the whole fleet segment behind it to stop.
    """

    id = "R02"
    severity = "high"

    def __init__(self, profile):
        super().__init__(profile)
        self.recent: dict[str, deque] = defaultdict(deque)
        self.last_seen: dict[str, float] = {}
        self.fired: set[str] = set()

    def feed(self, e, t):
        if not _lost(e) or not e["data"].get("serving_tower"):
            return []
        tw, truck = e["data"]["serving_tower"], e["source"]
        q = self.recent[tw]
        while q and t - q[0][0] > WINDOW_S:
            q.popleft()
        q.append((t, truck))
        trucks = sorted({x[1] for x in q})
        if t - self.last_seen.get(tw, t) > 120:
            self.fired.discard(tw)
        self.last_seen[tw] = t
        if len(trucks) >= 2 and tw not in self.fired:
            self.fired.add(tw)
            return [self.alert(t, tw, f"{len(trucks)} trucks lost heartbeat through {tw}", trucks=trucks)]
        return []


class SingleTruckHeartbeat(Rule):
    """R03 single-truck heartbeat loss.

    Detects: one truck losing its heartbeat while the tower it was using is healthy and its other trucks are fine.
      That points at the truck, its radio, or a targeted action, not at the network.
    Logic: a `heartbeat_lost` safe-stop with a named tower. After 40 s, alert if no other truck stopped through the
      same tower in the window around it and the tower's latest snapshot status is `up`.
    Known false positives: a truck whose own radio fails for an ordinary hardware reason (that is still a fault
      worth a ticket, but not an attack signal on its own); a tower that degrades without reporting it.
    Response: isolate the truck, check its heartbeat sequence and logs, and compare with other trucks on the tower.
    """

    id = "R03"
    severity = "medium"

    def __init__(self, profile):
        super().__init__(profile)
        self.events: dict[str, list] = defaultdict(list)  # tower -> [(t, truck)]
        self.status: dict[str, str] = {}
        self.pending: list[tuple[float, str, str]] = []

    def _settle(self, now):
        out, keep = [], []
        for t0, truck, tw in self.pending:
            if now - t0 < WINDOW_S:
                keep.append((t0, truck, tw))
                continue
            others = {x for tt, x in self.events[tw] if abs(tt - t0) <= WINDOW_S and x != truck}
            if not others and self.status.get(tw) == "up":
                out.append(self.alert(t0, truck, f"{truck} lost heartbeat; {tw} is healthy and no other truck "
                                      "on it was affected", tower=tw, tower_status="up"))
        self.pending = keep
        return out

    def feed(self, e, t):
        out = self._settle(t)
        if e["type"] == "device_snapshot" and e["source"].startswith("TWR-"):
            self.status[e["source"]] = e["data"].get("status")
        elif e["type"] == "state_change" and e["source"].startswith("TWR-") and e["data"].get("field") == "status":
            self.status[e["source"]] = e["data"].get("to")
        elif _lost(e) and e["data"].get("serving_tower"):
            tw = e["data"]["serving_tower"]
            self.events[tw].append((t, e["source"]))
            self.pending.append((t, e["source"], tw))
        return out

    def finish(self):
        return self._settle(float("inf"))
