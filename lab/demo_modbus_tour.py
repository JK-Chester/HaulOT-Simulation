"""Live demo: every device type the lab serves over Modbus/TCP, read and written with a plain independent client.

Needs the lab running with Modbus on, in another terminal:
    python -m haulsim live config/scenario_xl.yaml --speed 1 --modbus

Then, here:
    python lab/demo_modbus_tour.py

Three parts, one per device type in docs/register_maps.md:
  1. GATE-01  (unit 1)   - write a coil, watch the boom physically open and close
  2. TWR-01   (unit 201) - read live telemetry, then prove it is genuinely read-only
  3. CRUSHER-01 (unit 101) - write a coil (stop/start) and the one writable holding register
     (the high-level alarm setpoint), then restore it

Nothing here is a vendor product or a real device; see docs/register_maps.md and SECURITY.md.
"""

from __future__ import annotations

import sys
import time

from pymodbus.client import ModbusTcpClient

GATE_STATE = {0: "closed", 1: "opening", 2: "open", 3: "closing", 4: "fault"}
TOWER_STATUS = {0: "down", 1: "degraded", 2: "up"}
CRUSHER_STATUS = {0: "idle", 1: "running", 2: "full"}


def banner(title):
    print(f"\n{'=' * 60}\n{title}\n{'=' * 60}")


def watch(label, read_fn, seconds, done_fn=lambda v: False):
    t0, last = time.monotonic(), None
    while time.monotonic() - t0 < seconds:
        v = read_fn()
        if v != last:
            print(f"  t+{time.monotonic() - t0:4.1f}s  {label}: {v}")
            last = v
            if done_fn(v):
                break
        time.sleep(0.2)


def part1_gate(c):
    banner("Part 1 / 3 - GATE-02 (unit 2): a coil write opens a physical boom gate")
    print("(using GATE-02, by the workshop - GATE-01 and GATE-03 sit on roads with near-constant truck\n"
          " traffic, so the simulation's own logic keeps re-opening them for passing trucks regardless of\n"
          " what we write; that is real, correct behaviour, just not a clean one-command demo)")

    def gate():
        s, pos, _ = c.read_input_registers(0, count=3, device_id=2).registers
        return GATE_STATE[s], pos
    if gate()[0] != "closed":
        print("(not closed from an earlier run - closing it first so the demo starts clean)")
        c.write_coil(0, False, device_id=2)
        for _ in range(30):
            if gate()[0] == "closed":
                break
            time.sleep(0.5)
    print(f"Before: state={gate()[0]}, position={gate()[1]}%")
    print("Writing function 5 (write single coil), unit 2, address 0 (cmd_open), value 1 ...")
    w = c.write_coil(0, True, device_id=2)
    print("  -> accepted" if not w.isError() else "  -> FAILED")
    watch("GATE-02", gate, 6)
    print("The gate holds itself open for a while, then closes on its own when no one re-requests it:")
    watch("GATE-02", gate, 18, done_fn=lambda v: v[0] == "closed")


def part2_tower(c):
    banner("Part 2 / 3 - TWR-01 (unit 201): read-only telemetry, and proof it really is read-only")

    def tower():
        s, lat, loss, cpu, mem, trucks = c.read_input_registers(0, count=6, device_id=201).registers
        return (TOWER_STATUS[s], lat / 10, loss / 100, cpu / 10, mem / 10, trucks)
    status, lat, loss, cpu, mem, trucks = tower()
    print(f"Live read (function 4, unit 201): status={status}  latency={lat}ms  "
          f"packet_loss={loss}%  cpu={cpu}%  mem={mem}%  connected_trucks={trucks}")
    print("\nNow trying to WRITE to it anyway (function 6, address 0) - the register map says this must be refused:")
    w = c.write_register(0, 0, device_id=201)
    if w.isError():
        print(f"  -> refused by the server: exception code {w.exception_code} (illegal data address)")
        print("     Nothing here is writable by convention only - the protocol itself enforces it.")
    else:
        print("  -> UNEXPECTED: the write was accepted (this would be a bug)")


def part3_crusher(c):
    banner("Part 3 / 3 - CRUSHER-01 (unit 101): a coil write (stop/start), and the one writable register")

    def crusher():
        s, lvl = c.read_input_registers(0, count=2, device_id=101).registers
        return CRUSHER_STATUS[s], lvl / 10
    print(f"Before: status={crusher()[0]}, level={crusher()[1]}%")
    print("Writing function 5, unit 101, address 0 (running), value 0 - stopping the crusher mid-operation ...")
    c.write_coil(0, False, device_id=101)
    time.sleep(1.5)
    print(f"  running coil now reads: {c.read_coils(0, count=1, device_id=101).bits[0]}")
    print("Restarting it (value 1) ...")
    c.write_coil(0, True, device_id=101)
    time.sleep(1.5)
    print(f"  running coil now reads: {c.read_coils(0, count=1, device_id=101).bits[0]}")

    print("\nThe high-level alarm setpoint is the one writable holding register in the whole map "
          "(function 6, address 0):")
    before = c.read_holding_registers(0, count=1, device_id=101).registers[0] / 10
    print(f"  before: {before}%")
    print("  writing 20.0% ...")
    c.write_register(0, 200, device_id=101)
    time.sleep(1.5)  # a write is only applied at the start of the next simulation tick (tick_s, default 1 s)
    print(f"  now: {c.read_holding_registers(0, count=1, device_id=101).registers[0] / 10}%")
    print(f"  restoring to {before}% ...")
    c.write_register(0, round(before * 10), device_id=101)
    time.sleep(1.5)
    print(f"  restored: {c.read_holding_registers(0, count=1, device_id=101).registers[0] / 10}%")


def main():
    print("Connecting to the lab's Modbus TCP server at 127.0.0.1:5020 ...")
    c = ModbusTcpClient("127.0.0.1", port=5020, timeout=3)
    if not c.connect():
        sys.exit("Could not connect. Is the lab running with --modbus?")
    print("Connected - this is a plain pymodbus client, independent of the simulator's own code.")
    part1_gate(c)
    part2_tower(c)
    part3_crusher(c)
    c.close()
    print("\nDone. Every read and write above went out as real Modbus/TCP frames on 127.0.0.1:5020 - "
          "capture that port in Wireshark (see docs/security/wireshark_walkthrough.md) for the same proof "
          "at the packet level.")


if __name__ == "__main__":
    main()
