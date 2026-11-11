"""Modbus TCP field-bus bridge for the simulated plant devices (gates, comms towers, crusher).

Not an OutputAdapter: it also carries commands back in. The design keeps the simulation deterministic:

* the network thread never touches simulation objects. Reads are answered from a register bank that the tick loop
  refreshes once per tick (publish); writes are only queued;
* the tick loop applies queued writes at the START of the next tick, in arrival order (apply_writes), through the
  devices' own handle_command(), and emits one `modbus_write` event per attempt;
* every attempt is also appended to a journal; `replay` re-applies a journal at the recorded ticks with no network, so
  a run with a real client can be reproduced byte for byte.

The server speaks plain Modbus/TCP (function codes 1, 2, 3, 4, 5, 15 and exception replies) on the standard
library, so the write hand-off and the client address are under our control. Register layout: docs/register_maps.md.
Everything is simulated; the default bind address is loopback.
"""

from __future__ import annotations

import asyncio
import collections
import json
import re
import struct
import threading
from pathlib import Path
from typing import Any

LOOPBACK = {"127.0.0.1", "::1", "localhost"}
WILDCARD = {"", "0.0.0.0", "::"}
MAX_QUEUE = 10_000  # writes waiting for the next tick; beyond this the server answers "server device busy"

_UNIT_BASE = {"GATE": 0, "CRUSHER": 100, "TWR": 200}  # unit id = base + the number in the device id
_X10 = lambda v: round(v * 10)
_X100 = lambda v: round(v * 100)
_INT = lambda v: round(v)

# per device kind: coils and discrete inputs are snapshot keys; input registers are (key, encoder)
MAPS: dict[str, dict[str, Any]] = {
    "GATE": {"coils": ["cmd_open"], "di": ["vehicle_present"],
             "ir": [("state", {"closed": 0, "opening": 1, "open": 2, "closing": 3, "fault": 4}.__getitem__),
                    ("position_pct", _INT), ("fault_code", _INT)]},
    "TWR": {"coils": [], "di": [],
            "ir": [("status", {"down": 0, "degraded": 1, "up": 2}.__getitem__), ("latency_ms", _X10),
                   ("packet_loss_pct", _X100), ("cpu_pct", _X10), ("mem_pct", _X10), ("connected_trucks", _INT)]},
    "CRUSHER": {"coils": ["running"], "di": ["high_level_alarm", "dump_permitted"],
                "ir": [("status", {"idle": 0, "running": 1, "full": 2}.__getitem__), ("level_pct", _X10)]},
}
COMMANDS = {("GATE", "cmd_open"): ("close", "open"), ("CRUSHER", "running"): ("stop", "start")}  # (value 0, value 1)
HR_WRITABLE = {"CRUSHER": 1}  # holding register 0 of a crusher is the high-level setpoint (percent x10); all else is read-only


def unit_of(device_id: str) -> tuple[int, str] | None:
    m = re.fullmatch(r"(GATE|CRUSHER|TWR)-(\d+)", device_id)
    if not m:
        return None
    unit = _UNIT_BASE[m[1]] + int(m[2])
    return (unit, m[1]) if 1 <= unit <= 247 else None


class FieldbusBridge:
    def __init__(self, host: str = "127.0.0.1", port: int = 5020, journal: str | Path | None = None,
                 replay: str | Path | None = None, serve: bool = True):
        if host in WILDCARD:
            raise ValueError("refusing to listen on all interfaces: give the address of one interface, "
                             "for example the host-only adapter")
        self.host, self.port, self.serve = host, port, serve and replay is None
        self.exposed = host not in LOOPBACK
        self.lock = threading.Lock()
        self.units: dict[int, tuple[Any, str]] = {}  # unit -> (device, kind)
        self.bank: dict[int, dict[str, list]] = {}
        self.queue: collections.deque[dict] = collections.deque()
        self.epoch = 0
        self._journal = open(journal, "w", encoding="utf-8", newline="\n") if journal else None  # noqa: SIM115
        self._replay: dict[int, list[dict]] | None = None
        if replay:
            self._replay = collections.defaultdict(list)
            for line in Path(replay).read_text(encoding="utf-8").splitlines():
                rec = json.loads(line)
                if rec["epoch"] == 1:
                    self._replay[rec["tick"]].append(rec)
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None

    # ---- simulation side (called from the tick loop) ----
    def attach(self, sim) -> None:
        """Bind to a (new) Simulation. The server keeps running across restarts."""
        units = {}
        for dev in sim.devices:
            u = unit_of(dev.device_id)
            if u:
                units[u[0]] = (dev, u[1])
        with self.lock:
            self.units, self.epoch = units, self.epoch + 1
            self.queue.clear()
        self.publish(sim)

    def publish(self, sim) -> None:
        bank = {}
        for unit, (dev, kind) in self.units.items():
            snap, m = dev.snapshot(), MAPS[kind]
            ir = [max(0, min(65535, enc(snap[k]))) for k, enc in m["ir"]]
            # holding registers mirror the input registers; a crusher puts its writable setpoint first (read from the
            # device, not its snapshot, so the baseline event log is unchanged)
            hr = [max(0, min(65535, round(dev.high_level_pct * 10))), *ir] if kind == "CRUSHER" else ir
            bank[unit] = {"coils": [bool(snap[k]) for k in m["coils"]], "di": [bool(snap[k]) for k in m["di"]],
                          "ir": ir, "hr": hr}
        with self.lock:
            self.bank = bank

    def apply_writes(self, sim) -> None:
        tick = sim.clock.ticks
        if self._replay is not None:
            items = self._replay.pop(tick, [])
        else:
            with self.lock:
                items = list(self.queue)
                self.queue.clear()
        for it in items:
            dev_kind = self.units.get(it["unit"])
            if not dev_kind:
                continue
            dev, kind = dev_kind
            if it["illegal"]:
                result = "illegal_address"
            elif it["function"] in (6, 16):
                ok = dev.handle_command("set_high_level", it["value"] / 10.0)
                result = "applied" if ok else "refused_by_device"
            else:
                cmd = COMMANDS[(kind, MAPS[kind]["coils"][it["address"]])][1 if it["value"] else 0]
                result = "applied" if dev.handle_command(cmd) else "refused_by_device"
            sim.emit("modbus_write", dev.device_id, {"unit": it["unit"], "function": it["function"],
                                                     "address": it["address"], "value": it["value"],
                                                     "client": it["client"], "result": result})
            if self._journal:
                self._journal.write(json.dumps({"epoch": self.epoch, "tick": tick, **it}, separators=(",", ":")) + "\n")
                self._journal.flush()

    # ---- network side ----
    def _submit(self, items: list[dict]) -> bool:
        with self.lock:
            if len(self.queue) + len(items) > MAX_QUEUE:
                return False
            self.queue.extend(items)
        return True

    def _respond(self, unit: int, pdu: bytes, client: str) -> bytes:
        fc = pdu[0] if pdu else 0
        exc = lambda code: bytes([fc | 0x80, code])
        with self.lock:
            dev_kind, bank = self.units.get(unit), self.bank.get(unit)
        if not dev_kind or bank is None:
            return exc(0x0B)  # gateway target device failed to respond: no such unit
        _, kind = dev_kind
        n_coils = len(MAPS[kind]["coils"])

        def item(function, address, value, illegal):
            return {"unit": unit, "function": function, "address": address, "value": value, "client": client,
                    "illegal": illegal}
        try:
            if fc in (1, 2, 3, 4):
                addr, qty = struct.unpack(">HH", pdu[1:5])
                if len(pdu) != 5 or not 1 <= qty <= (2000 if fc in (1, 2) else 125):
                    return exc(0x03)
                table = bank["coils"] if fc == 1 else bank["di"] if fc == 2 else bank["hr"] if fc == 3 else bank["ir"]
                if addr + qty > len(table):
                    return exc(0x02)
                vals = table[addr:addr + qty]
                if fc in (1, 2):
                    data = bytearray((qty + 7) // 8)
                    for i, v in enumerate(vals):
                        data[i // 8] |= int(v) << (i % 8)
                    return bytes([fc, len(data)]) + bytes(data)
                return bytes([fc, qty * 2]) + b"".join(struct.pack(">H", v) for v in vals)
            if fc == 5:
                addr, val = struct.unpack(">HH", pdu[1:5])
                if len(pdu) != 5 or val not in (0, 0xFF00):
                    return exc(0x03)
                illegal = addr >= n_coils
                if not self._submit([item(5, addr, int(val == 0xFF00), illegal)]):
                    return exc(0x06)
                return exc(0x02) if illegal else pdu
            if fc == 15:
                addr, qty, bc = struct.unpack(">HHB", pdu[1:6])
                if len(pdu) != 6 + bc or not 1 <= qty <= 1968 or bc != (qty + 7) // 8:
                    return exc(0x03)
                bits = [(pdu[6 + i // 8] >> (i % 8)) & 1 for i in range(qty)]
                illegal = addr + qty > n_coils
                items = [item(15, addr, bits[0], True)] if illegal else \
                    [item(15, addr + i, b, False) for i, b in enumerate(bits)]
                if not self._submit(items):
                    return exc(0x06)
                return exc(0x02) if illegal else bytes([fc]) + struct.pack(">HH", addr, qty)
            if fc in (6, 16):  # only a crusher's holding register 0 (the high-level setpoint) is writable
                if fc == 6:
                    addr, val = struct.unpack(">HH", pdu[1:5])
                    if len(pdu) != 5:
                        return exc(0x03)
                    vals = [val]
                else:
                    addr, qty, bc = struct.unpack(">HHB", pdu[1:6])
                    if len(pdu) != 6 + bc or not 1 <= qty <= 123 or bc != 2 * qty:
                        return exc(0x03)
                    vals = list(struct.unpack(f">{qty}H", pdu[6:6 + bc]))
                illegal = addr + len(vals) > HR_WRITABLE.get(kind, 0)
                items = [item(fc, addr, vals[0], True)] if illegal else                     [item(fc, addr + i, v, False) for i, v in enumerate(vals)]
                if not self._submit(items):
                    return exc(0x06)
                if illegal:
                    return exc(0x02)
                return pdu if fc == 6 else bytes([fc]) + struct.pack(">HH", addr, len(vals))
        except struct.error:
            return exc(0x03)
        return exc(0x01)  # illegal function

    async def _client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        peer = writer.get_extra_info("peername")
        client = f"{peer[0]}:{peer[1]}"
        try:
            while True:
                tid, pid, ln, unit = struct.unpack(">HHHB", await reader.readexactly(7))
                if pid != 0 or not 2 <= ln <= 254:
                    break
                resp = self._respond(unit, await reader.readexactly(ln - 1), client)
                writer.write(struct.pack(">HHHB", tid, 0, len(resp) + 1, unit) + resp)
                await writer.drain()
        except (asyncio.IncompleteReadError, ConnectionError):
            pass
        finally:
            writer.close()

    def start(self) -> None:
        if not self.serve or self._thread:
            return
        ready, err = threading.Event(), []

        def run() -> None:
            loop = asyncio.new_event_loop()
            self._loop = loop
            asyncio.set_event_loop(loop)
            try:
                srv = loop.run_until_complete(asyncio.start_server(self._client, self.host, self.port))
            except OSError as e:
                err.append(e)
                ready.set()
                return
            self.port = srv.sockets[0].getsockname()[1]
            ready.set()
            loop.run_forever()
            srv.close()
            loop.run_until_complete(srv.wait_closed())
            tasks = asyncio.all_tasks(loop)
            for t in tasks:
                t.cancel()
            loop.run_until_complete(asyncio.gather(*tasks, return_exceptions=True))
            loop.close()

        self._thread = threading.Thread(target=run, name="modbus-server", daemon=True)
        self._thread.start()
        ready.wait()
        if err:
            self._thread = None
            raise err[0]

    def close(self) -> None:
        if self._loop and self._thread:
            self._loop.call_soon_threadsafe(self._loop.stop)
            self._thread.join(timeout=5)
            self._thread = None
        if self._journal:
            self._journal.close()
            self._journal = None
