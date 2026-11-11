"""Live demo: open GATE-01 with a raw Modbus/TCP write and watch the state change, for recording/screenshotting.

Needs the lab running with Modbus on, in another terminal:
    python -m haulsim live config/scenario_xl.yaml --speed 1 --modbus

Then, here:
    python lab/demo_modbus_proof.py
"""

from __future__ import annotations

import sys
import time

from pymodbus.client import ModbusTcpClient

STATE = {0: "closed", 1: "opening", 2: "open", 3: "closing", 4: "fault"}


def read(c):
    s, pos, fault = c.read_input_registers(0, count=3, device_id=1).registers
    return STATE[s], pos, fault


def main():
    print("Connecting to the lab's Modbus TCP server at 127.0.0.1:5020 ...")
    c = ModbusTcpClient("127.0.0.1", port=5020, timeout=3)
    if not c.connect():
        sys.exit("Could not connect. Is the lab running with --modbus?")
    print("Connected.\n")

    state, pos, _ = read(c)
    print(f"GATE-01 before: state={state}  position={pos}%")
    if state != "closed":
        print("(not currently closed — this is still fine, just a different starting point)")

    print("\nSending a raw Modbus write: function 5 (write single coil), unit 1 (GATE-01), "
          "address 0, value 1 ...")
    t0 = time.monotonic()
    w = c.write_coil(0, True, device_id=1)
    print("Write accepted by the server." if not w.isError() else "Write FAILED.")
    print("(No HMI, no viewer, no script of the simulator's own — this is an independent client "
          "talking raw Modbus/TCP to the lab's own fictional plant.)\n")

    print("Watching GATE-01's real state over the raw protocol:")
    last = None
    while time.monotonic() - t0 < 15:
        state, pos, _ = read(c)
        if (state, pos) != last:
            print(f"  t+{time.monotonic() - t0:4.1f}s  state={state:<8} position={pos:3d}%")
            last = (state, pos)
        if state == "closed" and last and time.monotonic() - t0 > 2:
            break
        time.sleep(0.2)

    c.close()
    print("\nDone.")


if __name__ == "__main__":
    main()
