# Incident A4: crusher high-level setpoint tampered, then restored

**Status:** dataset mode (deterministic write journal, no network client in this repository). See
`attacks/journal.setpoint_tamper` and the register change in `docs/register_maps.md` (holding register 0 of a
crusher: the only writable register in the whole map).

## Summary

A client that is not the lab HMI writes the crusher's high-level alarm threshold (unit 101, holding register 0,
function 6, scaled x10) down from its normal 85% to 20%, then restores it to 85% after the attack window — the
"tamper, then restore to hide it" pattern the plan asked this scenario to cover.

## Timeline (dataset `setpoint_tamper`)

| Time | Event |
|---|---|
| 00:05:00 | `modbus_write` from `198.51.100.7:40013` (unit 101, function 6, address 0, value 200 = 20.0%) |
| 00:05:00–00:07:30 | `CRUSHER-01.high_level_pct` is 20%, so the high-level alarm trips far sooner than it should, or (if the operational threshold is read some other way) the lowered figure is simply wrong |
| 00:07:30 | `modbus_write` restoring the value to 850 (85.0%) |

## How it was detected

- **R08**: the write's client is outside the learned allowlist. Both the tamper and the restore are their own writes
  and their own alerts, 0 s time-to-detect.
- **Nothing reads the restored value back and confirms it matches the original** — this register map has no way to
  ask "what was the setpoint an hour ago", so a monitor that only sees the final state after the restore would see
  nothing wrong at all. R08 catching the write itself, at the time it happens, is the only reason this is caught.

## Operational impact

Safety, Equipment: a lowered threshold changes **when** the alarm fires, not whether the crusher is actually full,
so the alarm becomes unreliable at exactly the moment it matters. Because the attacker restores the value afterwards,
a review of current configuration after the fact would show nothing wrong — the live write is the only evidence.

## Control (risk register)

RR-08 (alarm thresholds or parameters tampered with) in `docs/security/risk_register.md`. Target control: a
write-allowlist and change-control process for parameters, plus an alarm on **any** write to this register,
whatever the value, since it is never legitimately written by anything in the current design (the HMI only reads
it).

## ATT&CK for ICS

T0836 Modify Parameter, T0838 Modify Alarm Settings (both verified against attack.mitre.org, see `threat_model.md`).
