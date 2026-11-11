# Phase 3 design note: Modbus TCP layer (approved; 3a built, 3b pending)

Nothing in Phase 3 is built yet. This note is based on reading `docs/register_maps.md`, `haulsim/output/base.py`, each
device's `snapshot()` and `handle_command()`, `Simulation.step()` and the `Live` run loop, and on the pymodbus
documentation (checked 2026-11-11).

## 1. What the code looks like today

- `OutputAdapter.emit(Event)` is **output only**. It never sees the devices and cannot send anything back, so a Modbus
  server cannot be a plain `OutputAdapter`. It needs a hook into the tick loop.
- Devices already have the right shape: flat `snapshot()` dicts and `handle_command(name, value)` returning a bool.
  - `BoomGate`: `open`, and `close` (refused while `vehicle_present`; refused entirely while in `fault`).
  - `CrusherBin`: `start`, `stop`.
  - `CommsTower`: no writable points (`handle_command` always returns False).
- `Simulation.step()` runs faults, gate inputs, device ticks, dispatcher, trucks, then periodic events. `Live._start()`
  rebuilds the `Simulation` on every restart (fleet size change, site save), so the server must outlive a simulation.
- Gate open requests from trucks already call `gate.handle_command("open")` inside `step()`; a Modbus write goes through
  the same door.

## 2. Hand-off without breaking determinism

```
network thread                          simulation thread (tick loop)
--------------                          -----------------------------
read request  -> reads REGISTER BANK    step() start: bridge.apply_writes()  <- drains WRITE QUEUE in arrival order,
write request -> validates, appends                    calls handle_command(), emits one `modbus_write` event
                 to WRITE QUEUE, replies                step() ... existing logic, unchanged ...
                 (echo, as a PLC would)  step() end:   bridge.publish()      -> copies snapshot() values into the
                                                                                 REGISTER BANK under a lock
```

- The network thread **never touches simulation objects.** Reads see a copy refreshed once per tick; writes are only
  queued. So a connected client cannot change anything until the next tick starts.
- Writes are applied at the **start** of a tick, in arrival order, so a given write schedule always produces the same
  result.
- The bridge is optional (`None` by default). With no `--modbus` the code path does not exist, so baseline output is
  untouched. With it on and **no client connected**, nothing is queued and output must be byte-identical (a new test).
- **Honest limit:** which tick a real network write lands in depends on wall-clock timing, so a live run with a real
  client is not reproducible by seed alone. Fix: every applied write is also appended to a **journal**
  (`tick, unit, function, address, value, client`), and `--modbus-replay journal.jsonl` re-applies those writes at the
  recorded ticks with no network. A replayed run is byte-identical. A test will prove it.
- Client address and port are written into `modbus_write` events. They come from the network, so they are only
  deterministic in a replay.
- The bridge uses no randomness and takes time only from the tick count.
- `--modbus` needs a paced run (`speed` > 0). At `speed: 0` the simulation finishes in seconds, so I would refuse that
  combination with a clear error.

## 3. Register mapping

Unit IDs (one per device), deterministic from the device ID, all within Modbus's 1 to 247:

| Device | Unit ID |
|---|---|
| `GATE-nn` | `nn` |
| `CRUSHER-nn` | `100 + nn` |
| `TWR-nn` | `200 + nn` |

Trucks are not on Modbus (they use the truck link stand-in, see decision 4).

Addresses follow `docs/register_maps.md` unchanged. One inconsistency to fix in that document: its intro says holding
registers, while its tables say input registers. I would treat the **tables as authoritative** (input registers, function
code 4) and also serve the same values as read-only holding registers (function code 3), because many HMI tools and
`mbpoll` read holding registers by default. Coils are readable (function 1) and writable (5 and 15); discrete inputs
(function 2) are read-only. Scaling (x10, x100) is as in the map, applied in the bridge, not in the devices.

Write behaviour:

| Write | Effect |
|---|---|
| gate `cmd_open` coil 1 / 0 | `handle_command("open")` / `("close")` |
| crusher `running` coil 1 / 0 | `handle_command("start")` / `("stop")` |
| anything else (towers, read-only points, unmapped addresses, other units) | Modbus exception "illegal data address" |

Every write attempt produces one `modbus_write` event at the next tick start, with
`result`: `applied`, `refused_by_device` (for example a gate close with a vehicle present) or `illegal_address`. That is
what a Modbus-aware monitor would see, and it flows into the telemetry file the Phase 1 detections read.

The register map has **no writable holding registers**, so parameter tampering (scenario A4) is not possible yet. I would
add one or two (for example the crusher's high-level threshold) in Phase 4 when A4 is built, not now.

## 4. Choices that need your decision

1. **Server implementation.** The plan says to pin `pymodbus` as an optional extra. The docs show why that is risky for
   the server side: three breaking changes in six minor releases (3.8: `request_tracer` removed; 3.10: `ModbusSlaveContext`
   became `ModbusDeviceContext`, `slave` became `device_id`; 3.13: datastore `getValues`/`setValues` removed in favour of
   `SimData`/`SimDevice`), the legacy datastores are to be replaced in 4.0, and the documented trace hooks do not give the
   client address that `modbus_write` needs.
   - **Option A (the plan as written):** pymodbus 3.16.2 pinned, server built on its `SimDevice` model. Needs me to read
     its source for the write hook and client address.
   - **Option B (my recommendation):** a small Modbus/TCP server on the standard library, about 200 lines covering function
     codes 1, 2, 3, 4, 5, 15 and exception replies. No server dependency, full control of the write hand-off and client
     address, and the wire format is plain for Wireshark. It is checked against **pymodbus used as an independent client**
     in the tests, and decoded by Wireshark in your VM. Risk: a hand-rolled protocol can have bugs, which the
     cross-check is meant to catch.
   - In both options `pymodbus==3.16.2` is the pinned `[modbus]` extra, used by the HMI client, attacks and tests.
2. **Bind address.** Default `127.0.0.1:5020` (502 needs elevated rights). A different host only through an explicit
   `--modbus-host`, with a printed warning for anything non-loopback. For your VM setup, that is the host-only adapter
   address.
3. **Phasing.** Phase 3 is large. I would split it: **3a** server, bridge, journal and replay, HMI client and tests;
   **3b** capture scripts, VM guide, network detections and the Wireshark walkthrough.
4. **Truck link (MQTT).** It needs a broker (Mosquitto) and `paho-mqtt`, and it is the least important part. I would
   **defer it**, keep Modbus as the priority as the plan allows, and state the gap in `realism_notes.md` (it already
   says an open-protocol stand-in is planned).
5. **Capture and rule testing.** None of `tshark`, `tcpdump`, Wireshark, Npcap, Suricata or Zeek is installed on this
   machine, so I cannot capture traffic here or test Suricata or Zeek rules against a capture, which the plan requires.
   Options: (a) you install them (here or in your VM) and I test; (b) I write the rules and mark them `TODO: verify`
   until you test them in the VM. In either case I would also write a pure-Python allowlist checker that reads a
   pcap/pcapng directly, so the baseline-versus-anomaly check works anywhere.
6. **HMI client source address.** Plan: a second loopback address (`127.0.0.2`) so its traffic differs from an attacker's.
   Windows normally accepts this; I will confirm when I run it.

## 5. Tests planned

Server starts and stops cleanly; a read returns the snapshot value; a gate and a crusher write reach `handle_command`
and produce the right `modbus_write` result; a write to a tower and to an unmapped address returns the exception and logs
`illegal_address`; the golden-output test passes with the server on and no client; a recorded run replays to identical
bytes; refuse `speed: 0`; refuse a non-loopback host unless given explicitly.

## 6. Acceptance (from the plan) and what I can verify here

- `python -m haulsim live config/scenario_xl.yaml --modbus` plus `lab/hmi_client.py` produce reads and writes that
  Wireshark decodes as Modbus/TCP: **I can verify the bytes with an independent client here; the Wireshark decode needs
  your VM.**
- Baseline capture raises zero network alerts: needs captures (decision 5).
- Nothing listens on a non-loopback address unless explicitly configured: testable here.
