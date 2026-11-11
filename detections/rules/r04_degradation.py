from __future__ import annotations

from .base import Rule


def thresholds(profile: dict, tower: str) -> tuple[float, float]:
    """Alert thresholds for a tower: baseline maximum with headroom, from detections/baseline_profile.json."""
    towers = profile["towers"]
    p = towers.get(tower) or {"latency_max": max(v["latency_max"] for v in towers.values()),
                              "loss_max": max(v["loss_max"] for v in towers.values())}
    return max(p["latency_max"] * 1.3, p["latency_max"] + 25), max(p["loss_max"] * 1.5, p["loss_max"] + 2)


class Degradation(Rule):
    """R04 latency or packet-loss degradation.

    Detects: a tower whose latency or packet loss stays well above what it showed in baseline runs. This is the only
      rule that sees packet loss, which degrades heartbeats without necessarily stopping any truck.
    Logic: tower snapshots (every 10 s). Thresholds are learned per tower from baseline runs on separate seeds
      (maximum seen, with headroom). Two consecutive snapshots over a threshold raise one alert; it re-arms once
      the tower is back under both.
    Known false positives: a legitimately busier network than the baseline; thresholds learned on a quiet fleet.
      The two-snapshot rule means detection is never faster than about 20 s.
    Response: check radio interference, backhaul and tower load; expect heartbeat timeouts if it worsens.
    """

    id = "R04"
    severity = "medium"

    def __init__(self, profile):
        super().__init__(profile)
        self.over: dict[str, int] = {}
        self.alerted: set[str] = set()

    def feed(self, e, t):
        if e["type"] != "device_snapshot" or not e["source"].startswith("TWR-"):
            return []
        src, d = e["source"], e["data"]
        lat_t, loss_t = thresholds(self.profile, src)
        lat, loss = d.get("latency_ms", 0), d.get("packet_loss_pct", 0)
        if lat <= lat_t and loss <= loss_t:
            self.over[src] = 0
            self.alerted.discard(src)
            return []
        self.over[src] = self.over.get(src, 0) + 1
        if self.over[src] >= 2 and src not in self.alerted:
            self.alerted.add(src)
            return [self.alert(t, src, f"{src} degraded: latency {lat} ms, packet loss {loss}%",
                               latency_ms=lat, packet_loss_pct=loss, latency_threshold=round(lat_t, 1),
                               loss_threshold=round(loss_t, 2))]
        return []
