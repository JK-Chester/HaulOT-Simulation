"""Deterministic Modbus write journals for the wire-mode attacks, dataset mode: no network, no live client.

Each function returns (tick, record) pairs in the exact shape `haulsim/output/modbus.py` writes to its own journal.
`write_journal()` saves them so `FieldbusBridge(replay=path)` can re-apply them at the recorded ticks, through
`run_scenario(..., bridge=...)`. That produces the same device-state effects and `modbus_write` events a live wire
attack over `attacks/common.py`'s guard would cause (gate actually opens, crusher actually stops, and so on), with
no socket ever opened and byte-identical output for a given seed. See docs/security/phase4_design_note.md section 4.

The `client` on every record is a label, not an address this module connects to or from — nothing here sends or
receives a single packet. Attack records use an address from RFC 5737 TEST-NET-2 (198.51.100.0/24), reserved for
documentation and never routable, so it can never collide with the real HMI's `127.0.0.2` or with any real host.
"""

from __future__ import annotations

import json
from pathlib import Path

ATTACKER = "198.51.100.7"  # RFC 5737 TEST-NET-2: a label only, see module docstring
HMI = "127.0.0.2"  # the lab HMI's address (lab/hmi_client.py); used for the legitimate baseline journal


def _rec(unit: int, function: int, address: int, value: int, client: str) -> dict:
    return {"unit": unit, "function": function, "address": address, "value": value, "client": client,
            "illegal": False}


def gate_hold_open(unit: int, start_tick: int, duration_s: int, client: str = f"{ATTACKER}:40011"
                   ) -> list[tuple[int, dict]]:
    """A1: hold a gate open by repeating the open command inside its hold-open window (haulsim/devices/gate.py:
    hold_open_s, 10 s by default), so the gate never has the chance to close itself."""
    return [(t, _rec(unit, 5, 0, 1, client)) for t in range(start_tick, start_tick + duration_s, 5)]


def crusher_stop(unit: int, start_tick: int, duration_s: int, client: str = f"{ATTACKER}:40012",
                 restore: bool = True) -> list[tuple[int, dict]]:
    """A1: stop the crusher mid-operation, then (if restore) start it again, matching the duration."""
    out = [(start_tick, _rec(unit, 5, 0, 0, client))]
    if restore:
        out.append((start_tick + duration_s, _rec(unit, 5, 0, 1, client)))
    return out


def setpoint_tamper(unit: int, start_tick: int, duration_s: int, value_pct: float, restore_pct: float = 85.0,
                    client: str = f"{ATTACKER}:40013") -> list[tuple[int, dict]]:
    """A4: lower the crusher's high-level alarm threshold (holding register 0, function 6), then restore it."""
    return [(start_tick, _rec(unit, 6, 0, round(value_pct * 10), client)),
            (start_tick + duration_s, _rec(unit, 6, 0, round(restore_pct * 10), client))]


def command_replay(start_tick: int, duration_s: int, period_s: int = 20,
                   sequence: tuple[tuple[int, int, int, int], ...] = ((1, 5, 0, 1), (101, 5, 0, 1)),
                   client: str = f"{ATTACKER}:40014") -> list[tuple[int, dict]]:
    """A5: resend a legitimate command sequence (here: gate open, crusher start) out of context, from a client
    that is not the HMI, repeated every period_s within the window."""
    out = []
    for t in range(start_tick, start_tick + duration_s, period_s):
        out += [(t + i, _rec(unit, fc, addr, val, client)) for i, (unit, fc, addr, val) in enumerate(sequence)]
    return out


def hmi_commands(start_tick: int, count: int, period_s: int = 300, client: str = f"{HMI}:41000"
                 ) -> list[tuple[int, dict]]:
    """The lab HMI's own legitimate commands (a gate open request, a crusher start), repeated: the baseline modbus
    traffic that `baseline_modbus` datasets and the `modbus_clients` allowlist are learned from."""
    out = []
    for i in range(count):
        t = start_tick + i * period_s
        out += [(t, _rec(1, 5, 0, 1, client)), (t + 1, _rec(101, 5, 0, 1, client))]
    return out


def write_journal(path: str | Path, entries: list[tuple[int, dict]]) -> None:
    """Write (tick, record) pairs as the journal format haulsim/output/modbus.py reads back: one JSON line per
    entry, epoch 1 (a fresh Simulation's bridge always attaches once, so its epoch is always 1)."""
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.writelines(json.dumps({"epoch": 1, "tick": tick, **rec}, separators=(",", ":")) + "\n" for tick, rec in sorted(entries, key=lambda e: e[0]))
