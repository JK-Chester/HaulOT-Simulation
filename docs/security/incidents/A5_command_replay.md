# Incident A5: a legitimate command sequence replayed out of context

**Status:** dataset mode (deterministic write journal, no network client in this repository). See
`attacks/journal.command_replay`.

## Summary

A client that is not the lab HMI resends the HMI's own ordinary command sequence — a gate-open request (unit 1,
function 5) followed a second later by a crusher-start command (unit 101, function 5) — at a time and from an
address the real HMI never used. The **content** of the replayed commands is indistinguishable from a legitimate
command, by design: the plan's own framing is that this is normal Modbus with no authentication, so "replay" here
means exactly what it says, not a protocol-level forgery.

## Timeline (dataset `command_replay`)

| Time | Event |
|---|---|
| 00:01:00, 00:01:01, … (background) | The real HMI (`127.0.0.2`) sends the same two commands periodically throughout the run |
| 00:05:00 | The replayed sequence starts from `198.51.100.7:40014`: write unit 1 function 5 (gate open), then write unit 101 function 5 (crusher start), one second apart |
| 00:05:20, 00:05:40, … | The pair repeats every 20 s for the attack's duration |
| 00:06:40 | The replay stops |

## How it was detected

- **R08**: every write in the replayed sequence comes from a client address outside the learned allowlist — this is
  the only thing that separates it from a legitimate command, since the function codes, units and values are
  ordinary.
- **N01** on a capture of the same traffic, for the same reason.
- **What this incident does not have:** any check on timing against a real prior request, or on whether the command
  matches an actual operator action. Content-based replay detection (comparing the exact bytes of a captured
  legitimate sequence against what is seen later) is listed as a candidate control, not something built here.

## Operational impact

Safety, Production, Equipment, depending on what is replayed: here, an unwarranted gate-open and crusher-start. If the
timing happens to coincide with circumstances where those commands are unsafe (a vehicle approaching, the crusher
mid-maintenance), the consequence is the same as if an operator had issued them in error — except no operator did.

## Control (risk register)

RR-01 and RR-06-adjacent considerations in `docs/security/risk_register.md`; the closest existing row is RR-01
(unauthorised commands). Target control: the same client allowlist as the other A1-family cases, plus sequence and
timing checks that would need to be layered on top of allowlisting — a replay from an allowed client is a harder
problem than this scenario covers, and is out of scope here.

## ATT&CK for ICS

T0848 Rogue Master, T1692.001 Unauthorized Message: Command Message, T0830 Adversary-in-the-Middle (all verified
against attack.mitre.org, see `threat_model.md`).
