# Register maps (invented, served over Modbus TCP since Phase 3)

Every device's `snapshot()` is a flat dict. This is the Modbus layout served by `haulsim/output/modbus.py`
(`--modbus`). Addresses are fictional and start at 0 for each device; there is one unit ID per device. Values are scaled
integers where the tables say so (x10, x100).

**Function codes.** Input registers (function 4) are authoritative. The same values are also served as holding
registers (function 3) at the same addresses, because many HMI tools read holding registers by default. Coils are read
with function 1 and written with 5 or 15; discrete inputs are read with function 2. Holding registers are read-only
except the one noted under CrusherBin below; every other write with function 6 or 16 is refused (exception 2, illegal
data address).

**Unit IDs** follow the device ID: `GATE-nn` is unit `nn`, `CRUSHER-nn` is `100 + nn`, `TWR-nn` is `200 + nn`.
A request for any other unit gets exception `0x0B` (no such device).

**Writes.** The network never touches a device directly. A write is queued, applied at the start of the next
simulation tick through the device's `handle_command()`, and logged as one `modbus_write` event
(`unit, function, address, value, client, result`, where `result` is `applied`, `refused_by_device` or `illegal_address`).
Each attempt is also appended to the journal if one is configured (`--modbus-journal`); `--modbus-replay` re-applies a
journal at the recorded ticks with no network, giving byte-identical output.

## BoomGate (GATE-nn)

| Name | Type | Address | Notes |
|---|---|---|---|
| `cmd_open` | coil (R/W) | 0 | write 1 = open request, 0 = close request (refused while `vehicle_present`) |
| `vehicle_present` | discrete input | 0 | interlock input |
| `state` | input reg | 0 | 0 closed, 1 opening, 2 open, 3 closing, 4 fault |
| `position_pct` | input reg | 1 | 0 to 100 |
| `fault_code` | input reg | 2 | 0 none, 1 stuck closed, 2 stuck open |

## CommsTower (TWR-nn)

| Name | Type | Address | Notes |
|---|---|---|---|
| `status` | input reg | 0 | 0 down, 1 degraded, 2 up |
| `latency_ms` | input reg | 1 | x10 |
| `packet_loss_pct` | input reg | 2 | x100 |
| `cpu_pct` | input reg | 3 | x10 |
| `mem_pct` | input reg | 4 | x10 |
| `connected_trucks` | input reg | 5 | count |

Read-only (`handle_command` always returns false): any write is refused with exception 2.

## CrusherBin (CRUSHER-nn)

| Name | Type | Address | Notes |
|---|---|---|---|
| `running` | coil (R/W) | 0 | `start` / `stop` processing |
| `high_level_alarm` | discrete input | 0 | level at or above `crusher_high_level_pct` |
| `dump_permitted` | discrete input | 1 | 0 when full or `crusher_full` fault active |
| `status` | input reg | 0 | 0 idle, 1 running, 2 full |
| `level_pct` | input reg | 1 | x10 |
| `high_level_setpoint_pct` | holding reg **(R/W)** | 0 | x10; the only writable register in the whole map (`set_high_level`, bounded 5 to 100). Not in `snapshot()`, so writing it does not change the baseline JSONL output — see `docs/security/incidents/A4_setpoint_tamper.md` |
