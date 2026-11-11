from __future__ import annotations

from .base import Rule


class CrusherInconsistency(Rule):
    """R06 crusher inconsistency.

    Detects: a crusher bin whose level jumps with no material delivered, for example a bin that suddenly reports
      full (blocking dumps and queuing trucks) with no dump event to explain it, or a spoofed level.
    Logic: between two consecutive crusher snapshots, a level rise of 15 points or more while no `dump` event named
      that crusher in the interval.
    Known false positives: a dump event that is lost or arrives late in the stream; a very large payload recorded
      in a different interval than the level reading.
    Response: confirm the level with a second sensor or a physical check before acting on it; do not release the
      dump permit on the strength of one reading.
    """

    id = "R06"
    severity = "high"
    JUMP = 15.0

    def __init__(self, profile):
        super().__init__(profile)
        self.last: dict[str, float] = {}
        self.dumps: dict[str, int] = {}

    def feed(self, e, t):
        if e["type"] == "dump":
            n = e["data"].get("node")
            self.dumps[n] = self.dumps.get(n, 0) + 1
            return []
        if e["type"] != "device_snapshot" or not e["source"].startswith("CRUSHER-"):
            return []
        src, lvl, out = e["source"], e["data"].get("level_pct", 0.0), []
        prev = self.last.get(src)
        if prev is not None and lvl - prev >= self.JUMP and not self.dumps.get(src):
            out.append(self.alert(t, src, f"{src} level rose {lvl - prev:.0f} points with no dump",
                                  previous_pct=prev, level_pct=lvl, status=e["data"].get("status"),
                                  dump_permitted=e["data"].get("dump_permitted")))
        self.last[src] = lvl
        self.dumps[src] = 0
        return out


class FleetStall(Rule):
    """R07 fleet stall.

    Detects: a large part of the fleet halted in safe-stop at once, whatever the cause. It is a consequence alarm:
      it says production has stopped, while R01 to R06 say why.
    Logic: from 1 Hz truck telemetry, the share of known trucks in `STOPPED_SAFE`. At 50% or more (and at least two
      trucks) for 20 s in a row, raise one alert; it re-arms when the share falls below the threshold.
    Known false positives: a planned fleet-wide stop; a small fleet where two trucks is already half.
    Response: treat as an incident, find the cause from the other rules, and hold dispatch until it is understood.
    """

    id = "R07"
    severity = "critical"
    SHARE, HOLD_S = 0.5, 20.0

    def __init__(self, profile):
        super().__init__(profile)
        self.state: dict[str, str] = {}
        self.since: float | None = None
        self.fired = False

    def feed(self, e, t):
        if e["type"] != "truck_telemetry":
            return []
        self.state[e["source"]] = e["data"].get("state")
        stopped = [k for k, v in self.state.items() if v == "STOPPED_SAFE"]
        if len(stopped) >= 2 and len(stopped) / len(self.state) >= self.SHARE:
            self.since = t if self.since is None else self.since
            if t - self.since >= self.HOLD_S and not self.fired:
                self.fired = True
                return [self.alert(t, "fleet", f"{len(stopped)} of {len(self.state)} trucks in safe-stop",
                                   stopped=sorted(stopped))]
        else:
            self.since, self.fired = None, False
        return []
