# Wireshark walkthrough: HaulSim OT Modbus/TCP

How to read the lab's Modbus traffic in Wireshark: the setup, what a normal poll cycle looks like, and the display filters
that separate the HMI from anything else. Capture steps are in `lab/README.md`.

**Status of this document.** Written from the protocol and the code, with Wireshark field names checked against
wireshark.org/docs/dfref (2026-11-11). **Wireshark is not installed on the development machine, so none of the filters
below has been run, and no screenshots exist yet.** Spots for screenshots are marked `[screenshot to add by hand]`. Treat
any mismatch you find as a documentation fix.

## 1. Make Wireshark decode port 5020

Wireshark decodes Modbus/TCP on port 502 by default; the lab uses **5020**, so it shows plain TCP until told otherwise.
Either:

- **Decode As:** Analyze, then Decode As, add `TCP port 5020` and choose `Modbus/TCP`; or
- set the **Modbus/TCP port** preference (Edit, Preferences, Protocols, Modbus/TCP). The field description for
  `mbtcp.cannot_classify` names this preference.

If packets show as "Modbus/TCP Cannot classify", the port is not set. [screenshot to add by hand]

## 2. What a normal poll cycle looks like

`lab/hmi_client.py` polls every device once per cycle (default every 5 s) over one TCP connection from the HMI address
(`127.0.0.2` on one machine). Each request has a response with the same transaction ID. Unit IDs: `GATE-nn` = `nn`,
`CRUSHER-nn` = `100 + nn`, `TWR-nn` = `200 + nn`.

| Device | Requests per cycle (function code) | Reads |
|---|---|---|
| each gate (units 1 to 3) | 1 (read coils), 2 (read discrete inputs), 4 (read input registers, 3 values) | `cmd_open`, `vehicle_present`, state, position, fault code |
| crusher (unit 101) | 1, 2 (2 values), 4 (2 values) | `running`, alarm and permit flags, status and level |
| each tower (units 201 to 212) | 4 (read input registers, 6 values) | status, latency, packet loss, CPU, memory, connected trucks |

Every 12th cycle the HMI also writes a **gate open request** (function 5, write single coil, address 0, one gate in turn)
and a **crusher start** (function 5, unit 101). These are the only writes in the normal baseline. A write is answered with
an echo of the request, then applied by the simulation at its next tick (it appears as a `modbus_write` event, not in the
packet). [screenshot to add by hand: one poll cycle in the packet list]

## 3. Display filters

Field names (`mbtcp.*`, `modbus.*`) were checked against the Wireshark display filter reference.

| Goal | Filter |
|---|---|
| Everything on the lab port | `tcp.port == 5020` |
| Decoded Modbus/TCP only | `mbtcp` |
| One device (a tower, here unit 201) | `mbtcp.unit_id == 201` |
| One function code (write single coil) | `modbus.func_code == 5` |
| All writes (functions 5, 6, 15, 16) | `modbus.func_code in {5 6 15 16}` |
| Traffic from the HMI only | `ip.src == 127.0.0.2` |
| **Writes from anyone but the HMI** | `modbus.func_code in {5 6 15 16} && !(ip.src == 127.0.0.2)` |
| Function codes the HMI never uses (examples: diagnostics 8, device identification 43) | `modbus.func_code in {7 8 11 12 17 43}` |
| Exception responses (refused or invalid requests) | `modbus.exception_code` |
| Slow responses | `modbus.response_time > 0.5` |
| Request frame a response belongs to | `modbus.request_frame` |
| Reads at a given register address | `modbus.reference_num == 0` |

Useful columns: `mbtcp.unit_id`, `modbus.func_code`, `modbus.reference_num`, `modbus.exception_code`, `ip.src`.

## 4. What to look for

- **A write from a different address.** Filter above. The HMI is the only legitimate writer; anyone else writing a gate
  coil is the unauthorised-command case (threat `TM-01`).
- **Exceptions.** Exception code 2 (illegal data address) on a write means a client tried to write a read-only point
  (towers, registers). Exception `0x0B` means a request to a unit that does not exist, which is what scanning looks like.
- **Unusual function codes.** The HMI uses 1, 2, 4 and 5. Anything else is new.
- **Volume.** A burst of requests far above one poll per interval is a polling flood (threat `TM-17`). Statistics, then
  Conversations, then TCP shows packets per connection.
- **Replay.** A write that repeats a recorded command at an unexpected time. Compare with the `modbus_write` events: the
  simulation logs the tick each write took effect.

## 5. Cross-checking with the detections

The same questions are answered offline by `python -m detections.network` (see `detections/network/README.md`), which is
tested against synthetic captures built from real client bytes. Run it on your real capture and compare with what you see
here; any difference is worth explaining.
