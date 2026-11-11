"""Network detections on a Modbus/TCP capture: an allowlist learned from a baseline capture.

The baseline must contain only legitimate traffic (the lab HMI polling). Rules:

N01 write from an unknown client
    Detects: a write (function 5, 6, 15 or 16) from a client address that never appeared in the baseline, that is, anyone
      but the HMI. Maps to threats TM-01 and TM-16 (an unauthorised or rogue Modbus client).
    False positives: a legitimate second operator station not in the baseline; an HMI that changed address.
    Response: identify the host, block it at the plant conduit, and check what it wrote (the `modbus_write` events).
N02 function code never used in the baseline
    Detects: any client using a function code the baseline never used, such as diagnostics (8), device identification
      (43) or exception status (7). Reconnaissance or an unusual tool.
    False positives: a new but legitimate engineering tool.
N03 request pattern not in the baseline
    Detects: a (client, unit, function, address) combination the baseline never showed, with a function code that is
      otherwise normal: an unknown client reading (reconnaissance), or a known client probing beyond the HMI's normal
      poll list. Severity is medium for an unknown client, low for a known one.
    False positives: a device added after the baseline; a legitimate new reader.
N04 request rate far above the baseline (A6 polling flood)
    Detects: a client issuing requests in a 2-second window well above anything seen in the baseline (3x the busiest
      baseline window, floor of 6). This is the only thing a polling flood leaves behind: the bridge answers reads
      from a cached copy of each device's state, so a flood never reaches the simulation itself, never changes a
      device, and raises no telemetry-side alert — the request volume on the wire is the only evidence.
    False positives: a legitimate tool doing a fast bulk read; a baseline capture too short to show the HMI's own
      burst behaviour (capture a few full poll cycles).

Alerts use the same JSON shape as the telemetry rules (ts, rule_id, severity, source, summary, evidence). One alert is
raised per distinct (rule, client, unit, function, address) for N01 to N03, and once per client per sustained burst for
N04, with a count, so a flood does not drown the output.
"""

from __future__ import annotations

import json
from collections import OrderedDict, defaultdict, deque
from datetime import UTC, datetime
from pathlib import Path

from .pcap import requests

WRITE_FCS = {5, 6, 15, 16}
RATE_WINDOW_S = 2.0
RATE_MARGIN, RATE_FLOOR = 3.0, 6


def _max_in_window(times: list[float], window: float) -> int:
    times, best, i = sorted(times), 0, 0
    for j in range(len(times)):
        while times[j] - times[i] > window:
            i += 1
        best = max(best, j - i + 1)
    return best


def learn(pcaps: list[str | Path], port: int = 5020) -> dict:
    clients, functions, tuples = set(), set(), set()
    times: dict[str, list[float]] = defaultdict(list)
    for p in pcaps:
        for r in requests(p, port):
            clients.add(r.client)
            functions.add(r.function)
            tuples.add((r.client, r.unit, r.function, r.address))
            times[r.client].append(r.ts)
    max_rate = max((_max_in_window(t, RATE_WINDOW_S) for t in times.values()), default=0)
    return {"port": port, "clients": sorted(clients), "functions": sorted(functions),
            "tuples": sorted(tuples, key=lambda t: (t[0], t[1], t[2], -1 if t[3] is None else t[3])),
            "max_rate_2s": max_rate}


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def check(pcap: str | Path, allow: dict, port: int | None = None) -> list[dict]:
    clients, functions = set(allow["clients"]), set(allow["functions"])
    tuples = {tuple(t) for t in allow["tuples"]}
    threshold = max(RATE_FLOOR, allow.get("max_rate_2s", 0) * RATE_MARGIN)
    found: OrderedDict[tuple, dict] = OrderedDict()
    recent: dict[str, deque] = defaultdict(deque)
    flooding: set[str] = set()

    def hit(rule, severity, r, summary, **evidence):
        key = (rule, r.client, r.unit, r.function, r.address)
        if key in found:
            found[key]["evidence"]["count"] += 1
            return
        found[key] = {"ts": _iso(r.ts), "rule_id": rule, "severity": severity, "source": r.client, "summary": summary,
                      "evidence": {**evidence, "count": 1}}

    for r in requests(pcap, port or allow["port"]):
        q = recent[r.client]
        q.append(r.ts)
        while q[-1] - q[0] > RATE_WINDOW_S:
            q.popleft()
        if len(q) > threshold:
            if r.client not in flooding:
                flooding.add(r.client)
                hit("N04", "medium", r, f"{r.client} sent {len(q)} requests in {RATE_WINDOW_S:.0f} s (baseline "
                    f"busiest was {allow.get('max_rate_2s', 0)})", unit=r.unit, function=r.function, address=r.address,
                    rate_2s=len(q))
            continue  # a flood is scored as one anomaly, not also as N01/N02/N03 on every request in it
        elif len(q) <= 1:
            flooding.discard(r.client)
        ev = {"unit": r.unit, "function": r.function, "address": r.address}
        if r.function in WRITE_FCS and r.client not in clients:
            hit("N01", "high", r, f"write (function {r.function}) from unknown client {r.client}", **ev)
        elif r.function not in functions:
            hit("N02", "medium", r, f"function {r.function} never used in the baseline, from {r.client}", **ev)
        elif (r.client, r.unit, r.function, r.address) not in tuples:
            known = r.client in clients
            hit("N03", "low" if known else "medium", r,
                f"{'known' if known else 'unknown'} client {r.client} used unit {r.unit} function {r.function} "
                f"address {r.address}: not in the baseline", **ev)
    return sorted(found.values(), key=lambda a: (a["ts"], a["rule_id"]))


def save(allow: dict, path: str | Path) -> None:
    Path(path).write_text(json.dumps(allow, indent=1) + "\n", encoding="utf-8")


def load(path: str | Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))
