# detections/network/

Detections on captured Modbus/TCP traffic (Phase 3b).

| Piece | What it is | Tested here? |
|---|---|---|
| `pcap.py` | Standard-library pcap and pcapng reader that yields Modbus/TCP requests (Ethernet, BSD loopback, raw IP, Linux cooked; IPv4) | Yes, on synthetic captures |
| `modbus_net.py` | Allowlist learned from a baseline capture; rules N01 (write from unknown client), N02 (function code never used), N03 (request pattern not in the baseline), N04 (request rate far above the baseline — the A6 polling flood) | Yes |
| `suricata/` | Suricata rules and a `suricata.yaml` snippet | **No** (Suricata not installed): every rule is `TODO: verify` |
| `zeek/` | Zeek script: notice for a Modbus write from a non-HMI host | **No** (Zeek not installed): `TODO: verify` |

```bash
python -m detections.network learn out/pcap/baseline.pcapng -o out/modbus_allowlist.json
python -m detections.network check out/pcap/attack.pcapng --allowlist out/modbus_allowlist.json
```

The baseline capture must contain only legitimate traffic (the HMI polling). The HMI is whatever client address appears in
it. Alerts are JSON Lines in the same shape as the telemetry rules.

## What "tested" means here

The tests build captures from the **real request bytes** a pymodbus client sends to the simulator, wrapped in synthetic
Ethernet/IP/TCP headers (`tests/pcap_writer.py`). That exercises the reader and the checker, and shows a second baseline
raising no alerts and attack-like traffic raising the right ones. It is **not** a capture from a network. Real captures
(`lab/capture.sh`) and the Suricata and Zeek rules still need to be tried in the VM.

## Limits

- No TCP reassembly: a request split across segments is missed. Modbus requests are small, so this is rare.
- IPv4 only; the lab is IPv4.
- The client is identified by IP address only.
- N03 is noisy by design if the baseline is short: capture a few full poll cycles including a write.
- Suricata counts Modbus addresses from 1, the lab register map from 0.
