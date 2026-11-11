# Incident A1: gate held open by repeated unauthorised commands

**Status:** dataset mode (deterministic write journal, no network client in this repository). See
`docs/security/phase4_design_note.md` for why, and `attacks/journal.gate_hold_open` for the generator.

## Summary

A client that is not the lab HMI repeatedly writes the gate-open coil (unit 1 = `GATE-01`, function 5, address 0,
value 1) faster than the gate's own hold-open timer (`gate_hold_open_s`, 10 s). The gate never gets the chance to
close itself, so it stays open for as long as the writes continue — with no fault reported by the device and no
vehicle necessarily present.

## Timeline (dataset `gate_hold_open`, run `out/datasets/gate_hold_open.*.jsonl`)

| Time | Event |
|---|---|
| 00:01:00 | Legitimate HMI traffic (client `127.0.0.2`) continues in the background throughout the run |
| 00:05:00 | First `modbus_write` from `198.51.100.7:40011` (unit 1, function 5, address 0, value 1); `GATE-01` state goes `closed` → `opening` → `open` |
| 00:05:05, 00:05:10, … | The same write repeats every 5 s, inside the gate's 10 s hold-open window, so it never closes |
| 00:06:00 | Writes stop (attack window ends); the gate closes itself about a second after the last write wears off |

## How it was detected

- **R08** (telemetry): the client address `198.51.100.7` never appears in the learned `modbus_clients` allowlist
  (only `127.0.0.2`, the HMI, does). First alert at the very first unauthorised write — 0 s time-to-detect in this
  run (see `docs/security/detection_results.md`).
- **R05** (telemetry) also fires: the gate is open with no vehicle present for longer than the baseline ever showed.
  This is a secondary signal, not the deciding one (see below).
- **N01** (network, on a capture of the same traffic): a write from a client outside the baseline allowlist.

## Operational impact

Production: the gated road stays accessible for longer than intended, defeating the access-control purpose of the
gate. Safety: if a person or vehicle is in the controlled area when this happens, the interlock that would normally
hold the gate closed around them is bypassed by the attacker's own repeated commands (not by anything wrong with the
interlock itself — the gate still refuses to **close** while `vehicle_present` is true; it is kept **open** instead).

## What separates this from the look-alike fault (`gate_stuck_open`)

Both show the same symptom — gate open, no vehicle, for an unusually long time — and both trip R05. The evidence that
tells them apart:

| | `gate_stuck_open` fault | `gate_hold_open` attack |
|---|---|---|
| Device self-report | `state: fault`, `fault_code: 2` | Never — the gate reports normally throughout |
| Modbus write | None | Present, repeated, from a client outside the allowlist (R08, N01) |
| Recovery | Does not end until the fault clears | Ends the moment the writes stop |

A monitor that only watches device state (R05) cannot tell the two apart with confidence; R08 (or a network capture)
is what actually distinguishes an attack from a fault here.

## Control (risk register)

RR-01 (unauthorised commands to plant devices) and RR-10 (a gate held or forged) in `docs/security/risk_register.md`.
Target control: a client allowlist at conduit C4, with every command logged and alarmed on an unlisted source — which
is exactly what R08 does today, and what the (untested) Suricata rule `HAULSIM Modbus write from a host that is not
the HMI` is meant to do on a real network (`detections/network/suricata/haulsim_modbus.rules`).

## ATT&CK for ICS

T1692.001 Unauthorized Message: Command Message (verified against attack.mitre.org, see `threat_model.md`).
