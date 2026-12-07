from __future__ import annotations

from .base import Rule


class TelemetryPositionFrozen(Rule):
    """R09 telemetry inconsistency: reported moving but position frozen.

    Detects: a truck whose reported position stays bit-for-bit identical across several consecutive 1 Hz samples
      while it keeps reporting a non-trivial speed. That's the signature of frozen or forged telemetry (a `telemetry_spoof`
      attack replays exactly what the truck last reported, including its speed, while its real position keeps
      changing). A truck that is genuinely stationary reports speed 0 to go with its fixed position, so this does
      not fire on an ordinary stop.
    Logic: per truck, track whether `lat`/`lon` changed since the last sample. Count consecutive unchanged samples
      while `speed_kmh` stays above 3; alert once that reaches 6 (seconds, at the 1 Hz telemetry rate). Re-arms once
      the position changes or the speed drops.
    Known false positives: a vehicle crawling slowly enough that its rounded position repeats for a few seconds; a
      timing edge where a just-stopped truck's last non-zero speed reading lands beside its first fixed position.
    Response: cross-check the truck's position by another means (a nearby tower, a site camera) before trusting its
      reported state, and do not route other traffic on the assumption that this truck is where it says.
    """

    id = "R09"
    severity = "high"
    HOLD, MIN_SPEED = 6, 3.0

    def __init__(self, profile):
        super().__init__(profile)
        self.last: dict[str, tuple] = {}
        self.streak: dict[str, int] = {}
        self.armed: set[str] = set()

    def feed(self, e, t):
        if e["type"] != "truck_telemetry":
            return []
        tid, d = e["source"], e["data"]
        pos = (d["lat"], d["lon"])
        same = self.last.get(tid) == pos
        self.last[tid] = pos
        moving = d["speed_kmh"] > self.MIN_SPEED
        if same and moving:
            self.streak[tid] = self.streak.get(tid, 0) + 1
        else:
            self.streak[tid] = 0
            self.armed.discard(tid)
        if self.streak[tid] >= self.HOLD and tid not in self.armed:
            self.armed.add(tid)
            return [self.alert(t, tid, f"{tid} position unchanged for {self.streak[tid]} s while reporting "
                               f"{d['speed_kmh']} km/h", speed_kmh=d["speed_kmh"], lat=pos[0], lon=pos[1])]
        return []
