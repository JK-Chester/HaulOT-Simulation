from __future__ import annotations

from .base import Rule


class GateAnomaly(Rule):
    """R05 gate anomaly.

    Detects: a boom gate that does not do what it is told, or that stays open with nobody there.
    Logic (gate snapshots every 10 s):
      - commanded open but still closed: `cmd_open` = 1 and `position_pct` = 0 for two consecutive snapshots
        (stuck closed, or a failed actuator);
      - open with no vehicle: `position_pct` = 100 and `vehicle_present` = 0 for longer than the longest such run seen
        in baseline runs (stuck open, or an unauthorised hold-open that defeats the interlock).
      - self-reported fault: `state` = `fault` or `fault_code` != 0. This is the only way to see a gate stuck closed
        in the simulator, because trucks stop and never command it open. It is the weakest check: a compromised
        device can simply stop reporting a fault, so the two behavioural checks above matter more for attacks.
      Each alert's evidence carries `basis`: `behaviour` or `self_report`.
    Known false positives: a long manual hold-open for maintenance; a slow gate on a cold start.
    Response: send a gate inspection, hold trucks at the approach, and check who last commanded the gate.
    """

    id = "R05"
    severity = "high"

    def __init__(self, profile):
        super().__init__(profile)
        self.hold = max(profile.get("gate_open_empty_max_snapshots", 3) + 3, 6)
        self.closed_cmd: dict[str, int] = {}
        self.open_empty: dict[str, int] = {}
        self.latched: dict[str, set] = {}

    def feed(self, e, t):
        if e["type"] != "device_snapshot" or not e["source"].startswith("GATE-"):
            return []
        src, d = e["source"], e["data"]
        pos, out = d.get("position_pct", 0), []
        ev = {"state": d.get("state"), "position_pct": pos, "cmd_open": d.get("cmd_open"),
              "vehicle_present": d.get("vehicle_present"), "fault_code": d.get("fault_code")}
        latched = self.latched.setdefault(src, set())
        faulty = d.get("state") == "fault" or d.get("fault_code", 0) != 0
        if not faulty:
            latched.discard("fault")
        elif "fault" not in latched:
            latched.add("fault")
            out.append(self.alert(t, src, f"{src} reports a fault (code {d.get('fault_code')})", basis="self_report", **ev))
        stuck = d.get("cmd_open") == 1 and pos <= 0
        self.closed_cmd[src] = self.closed_cmd.get(src, 0) + 1 if stuck else 0
        if not stuck:
            latched.discard("closed")
        elif self.closed_cmd[src] >= 2 and "closed" not in latched:
            latched.add("closed")
            out.append(self.alert(t, src, f"{src} commanded open but still closed", basis="behaviour", **ev))
        idle_open = pos >= 100 and d.get("vehicle_present") == 0
        self.open_empty[src] = self.open_empty.get(src, 0) + 1 if idle_open else 0
        if not idle_open:
            latched.discard("open")
        elif self.open_empty[src] >= self.hold and "open" not in latched:
            latched.add("open")
            out.append(self.alert(t, src, f"{src} open with no vehicle for {self.open_empty[src] * 10} s",
                                  basis="behaviour", **ev))
        return out
