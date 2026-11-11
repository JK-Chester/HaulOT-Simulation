# Incident A6: a burst of Modbus reads (polling flood)

**Status:** network-only, proven against a synthetic capture (no live client in this repository). See
`detections/network/modbus_net.py` rule N04 and `tests/test_network.py`.

## Summary

A client sends many read requests in a short window, far above anything the baseline (the HMI's normal poll rate)
ever showed. Unlike every other attack in this set, this one has **no effect on the simulation at all**, and that
negative result is itself the finding.

## Why it cannot touch the simulation

The Modbus bridge (`haulsim/output/modbus.py`) answers every read from a register bank the tick loop refreshes once
per tick (`publish()`); the network thread never reads a live device. A flood of reads is simply answered faster,
up to whatever the server's own event loop can sustain — it never queues anything for the tick loop (only **writes**
do that, and the write queue is itself bounded at 10 000 entries, past which the server answers "server device
busy" rather than apply more). So a read flood cannot change a device's state, emit a spurious event, or disturb
determinism. This is a direct, designed consequence of keeping reads and writes isolated from the simulation for
Phase 3's determinism guarantee, documented at the time as a side benefit, not discovered after the fact.

## What a capture shows instead

In a synthetic test capture (`tests/test_network.py::test_a_read_burst_is_flagged_as_n04_not_flooded_with_n03`), 60
read requests sent 0.02 s apart from a client outside the baseline allowlist trip rule **N04**: the request rate in
a 2-second sliding window (`rate_2s`) exceeds three times the busiest window ever seen in the baseline, with a floor
of 6 requests. A handful of requests right at the start of the burst, before the rate crosses that threshold, may
still be flagged individually as N03 (new request pattern); once the rate crosses the threshold the rest of the
burst is reported as a single N04 alert with a count, not one alert per request.

## Operational impact

Production: if a real device's Modbus stack is weaker than a well-written stub (slower to respond, limited
connection handling), a flood like this could degrade or stall it in reality — this simulator's bridge happens to be
immune by its own design, which is a property of the lab, not a property to assume of a real plant controller.

## Control (risk register)

RR-12 (polling flood degrades plant controllers) in `docs/security/risk_register.md`. Target control: rate limiting
at the conduit and device-side request limits — which is exactly N04's purpose on the detection side, and the
(untested) Suricata/Zeek side has no equivalent rate rule yet; see the `TODO: verify` notes in
`detections/network/suricata/` and `detections/network/zeek/`.

## ATT&CK for ICS

T0814 Denial of Service (verified against attack.mitre.org, see `threat_model.md`) — though note the finding above:
in this lab, that denial of service does not reach the control it targets.
