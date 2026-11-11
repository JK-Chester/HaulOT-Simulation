# Incident A1: crusher stopped by an unauthorised command

**Status:** dataset mode (deterministic write journal, no network client in this repository). See
`attacks/journal.crusher_stop`.

## Summary

A client that is not the lab HMI writes the crusher's `running` coil (unit 101, function 5, address 0) to 0, stopping
it mid-operation, then (in this scenario) restores it to 1 after the attack window. While stopped, material keeps
arriving from trucks but is not processed, so the bin fills faster than normal — the same visible symptom as the
`crusher_full` fault, from a different cause.

## Timeline (dataset `crusher_stop`)

| Time | Event |
|---|---|
| 00:05:00 | `modbus_write` from `198.51.100.7:40012` (unit 101, function 5, address 0, value 0); `CRUSHER-01.running` → `False` |
| 00:05:00–00:07:30 | The bin fills from ongoing dumps with no processing drawing it down |
| 00:07:30 | `modbus_write` restoring `running` to 1 (`value 1`); the crusher resumes processing |

## How it was detected

- **R08**: the write's client (`198.51.100.7`) is outside the learned allowlist. 0 s time-to-detect on both the stop
  and the restore (each is its own write, its own alert window).
- **N01** on a capture of the same traffic, for the same reason.
- R06 (crusher inconsistency: a level jump with no matching dump) may also fire depending on how far the bin fills in
  the window; it is not the deciding evidence here, since a legitimate processing slowdown could look similar.

## Operational impact

Production: dumps queue or are refused once the bin is full, backing up the haul cycle. Equipment: a bin that fills
unexpectedly because processing was stopped, not because of genuine demand, risks a spill or a jammed hopper if no
one is watching for the cause.

## What separates this from the look-alike fault (`crusher_full`)

| | `crusher_full` fault | `crusher_stop` attack |
|---|---|---|
| Level change | Instant — the fault forces `level_pct` straight to 100 | Gradual — the bin fills at the normal dump rate with nothing draining it |
| Modbus write | None | Present: a `running = 0` write from an unlisted client, then a restore |
| `running` field | Unaffected by the fault | Goes to `0`, then back to `1` |

R06 alone, which only looks at the level trend, cannot reliably separate a genuine processing fault from a stopped
crusher. R08 (or a network capture showing the write) is the evidence that does.

## Control (risk register)

RR-01 and RR-07 (false crusher permit or level) in `docs/security/risk_register.md`. Target control: the same client
allowlist at conduit C4 as A1's gate case, plus an alarm whenever `running` changes with no matching maintenance
action logged.

## ATT&CK for ICS

T1692.001 Unauthorized Message: Command Message.
