"""Lab HMI / SCADA poller: the "normal" Modbus traffic that every later capture and detection is compared against.

Polls every gate, tower and crusher on a fixed interval and now and then sends a legitimate command (a gate open
request, a crusher start). Needs the optional dependency:  pip install -e ".[modbus]"

    python lab/hmi_client.py --host 127.0.0.1 --port 5020 --gates 3 --towers 12 --crushers 1

It connects from a second loopback address (127.0.0.2 by default) so its traffic can be told apart from anything
else in a capture. Only talk to the lab's own simulator, on loopback or an isolated host-only network.
"""

from __future__ import annotations

import argparse
import sys
import time

try:
    from pymodbus.client import ModbusTcpClient
except ImportError:
    sys.exit('pymodbus is not installed: pip install -e ".[modbus]"')

LOOPBACK = {"127.0.0.1", "::1", "localhost"}


def units(a) -> list[tuple[str, int]]:  # (kind, unit id), as in haulsim/output/modbus.py
    return ([("GATE", n) for n in range(1, a.gates + 1)] + [("CRUSHER", 100 + n) for n in range(1, a.crushers + 1)]
            + [("TWR", 200 + n) for n in range(1, a.towers + 1)])


def connect(a) -> ModbusTcpClient:
    for src in ([(a.source_ip, 0)] if a.source_ip else []) + [None]:
        c = ModbusTcpClient(a.host, port=a.port, source_address=src, timeout=3, retries=1)
        if c.connect():
            if src is None and a.source_ip:
                print(f"warning: could not use source address {a.source_ip}; connected without it", file=sys.stderr)
            return c
    sys.exit(f"cannot connect to {a.host}:{a.port}. Is the simulator running with --modbus?")


def poll(c: ModbusTcpClient, kind: str, unit: int) -> dict:
    if kind == "GATE":
        return {"cmd_open": c.read_coils(0, count=1, device_id=unit), "vehicle": c.read_discrete_inputs(0, count=1, device_id=unit),
                "regs": c.read_input_registers(0, count=3, device_id=unit)}
    if kind == "CRUSHER":
        return {"running": c.read_coils(0, count=1, device_id=unit), "flags": c.read_discrete_inputs(0, count=2, device_id=unit),
                "regs": c.read_input_registers(0, count=2, device_id=unit)}
    return {"regs": c.read_input_registers(0, count=6, device_id=unit)}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=5020)
    ap.add_argument("--source-ip", default="127.0.0.2", help="address to connect from; '' for the default")
    ap.add_argument("--gates", type=int, default=3)
    ap.add_argument("--towers", type=int, default=12)
    ap.add_argument("--crushers", type=int, default=1)
    ap.add_argument("--interval", type=float, default=5.0, help="seconds between poll cycles")
    ap.add_argument("--command-every", type=int, default=12, help="send a legitimate command every N cycles; 0 = never")
    ap.add_argument("--cycles", type=int, default=0, help="stop after N cycles; 0 = until interrupted")
    a = ap.parse_args(argv)
    if a.host not in LOOPBACK and not a.host.startswith(("10.", "192.168.", "172.")):
        sys.exit(f"refusing {a.host}: this client only talks to loopback or a private host-only address")

    c, cycle, errors = connect(a), 0, 0
    gate_units = [u for k, u in units(a) if k == "GATE"]
    try:
        while not a.cycles or cycle < a.cycles:
            for kind, unit in units(a):
                for r in poll(c, kind, unit).values():
                    errors += r.isError()
            cmd = ""
            if a.command_every and cycle % a.command_every == a.command_every - 1:
                if gate_units:  # rotate through the gates: a gate open request, as an operator would send
                    g = gate_units[(cycle // a.command_every) % len(gate_units)]
                    errors += c.write_coil(0, True, device_id=g).isError()
                    cmd = f" cmd: gate {g} open"
                if a.crushers:
                    errors += c.write_coil(0, True, device_id=101).isError()
                    cmd += " cmd: crusher start"
            cycle += 1
            print(f"cycle {cycle}: polled {len(units(a))} units, {errors} errors{cmd}", flush=True)
            time.sleep(a.interval)
    except KeyboardInterrupt:
        pass
    finally:
        c.close()
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
