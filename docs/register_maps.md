# Register maps (invented, for phase 2 Modbus mapping)

Every device's `snapshot()` is a flat dict. This is the intended Modbus layout. Addresses are
fictional and per device (unit ID = one per device). Holding registers are scaled integers.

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

Read-only in phase 1 (`handle_command` always returns false).

## CrusherBin (CRUSHER-nn)

| Name | Type | Address | Notes |
|---|---|---|---|
| `running` | coil (R/W) | 0 | `start` / `stop` processing |
| `high_level_alarm` | discrete input | 0 | level at or above `crusher_high_level_pct` |
| `dump_permitted` | discrete input | 1 | 0 when full or `crusher_full` fault active |
| `status` | input reg | 0 | 0 idle, 1 running, 2 full |
| `level_pct` | input reg | 1 | x10 |
