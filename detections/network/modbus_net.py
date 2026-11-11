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

Alerts use the same JSON shape as the telemetry rules (ts, rule_id, severity, source, summary, evidence). One alert is
raised per distinct (rule, client, unit, function, address), with a count, so a flood does not drown the output.
"""

from __future__ import annotations

import json
from collections import OrderedDict
from datetime import UTC, datetime
from pathlib import Path

from .pcap import requests

WRITE_FCS = {5, 6, 15, 16}


def learn(pcaps: list[str | Path], port: int = 5020) -> dict:
    clients, functions, tuples = set(), set(), set()
    for p in pcaps:
        for r in requests(p, port):
            clients.add(r.client)
            functions.add(r.function)
            tuples.add((r.client, r.unit, r.function, r.address))
    return {"port": port, "clients": sorted(clients), "functions": sorted(functions),
            "tuples": sorted(tuples, key=lambda t: (t[0], t[1], t[2], -1 if t[3] is None else t[3]))}


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def check(pcap: str | Path, allow: dict, port: int | None = None) -> list[dict]:
    clients, functions = set(allow["clients"]), set(allow["functions"])
    tuples = {tuple(t) for t in allow["tuples"]}
    found: OrderedDict[tuple, dict] = OrderedDict()

    def hit(rule, severity, r, summary):
        key = (rule, r.client, r.unit, r.function, r.address)
        if key in found:
            found[key]["evidence"]["count"] += 1
            return
        found[key] = {"ts": _iso(r.ts), "rule_id": rule, "severity": severity, "source": r.client, "summary": summary,
                      "evidence": {"unit": r.unit, "function": r.function, "address": r.address, "count": 1}}

    for r in requests(pcap, port or allow["port"]):
        if r.function in WRITE_FCS and r.client not in clients:
            hit("N01", "high", r, f"write (function {r.function}) from unknown client {r.client}")
        elif r.function not in functions:
            hit("N02", "medium", r, f"function {r.function} never used in the baseline, from {r.client}")
        elif (r.client, r.unit, r.function, r.address) not in tuples:
            known = r.client in clients
            hit("N03", "low" if known else "medium", r,
                f"{'known' if known else 'unknown'} client {r.client} used unit {r.unit} function {r.function} "
                f"address {r.address}: not in the baseline")
    return sorted(found.values(), key=lambda a: (a["ts"], a["rule_id"]))


def save(allow: dict, path: str | Path) -> None:
    Path(path).write_text(json.dumps(allow, indent=1) + "\n", encoding="utf-8")


def load(path: str | Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))
