# lab/

Lab tooling. Everything here stays on loopback or an isolated host-only network, and only ever talks to the simulated
devices.

| File | What it is |
|---|---|
| `hmi_client.py` | The normal HMI traffic: polls every device, sends occasional legitimate commands |
| `capture.sh`, `capture.ps1` | Capture the lab's Modbus/TCP traffic to `out/pcap/` (untested here: no capture tools on the dev machine) |

## Run the plant over Modbus TCP (one machine)

```bash
pip install -e ".[dev]"            # includes pymodbus, used only by the clients and tests
python -m haulsim live config/scenario_xl.yaml --speed 5 --modbus
python lab/hmi_client.py           # the normal HMI traffic, from 127.0.0.2
```

- Binds `127.0.0.1:5020` by default (port 502 needs elevated rights). `--modbus-host` and `--modbus-port` change it; a
  non-loopback address prints a warning, and all-interfaces addresses (`0.0.0.0`, `::`) are refused.
- `--modbus` needs a paced run (`--speed` above 0).
- `--modbus-journal FILE` records every write attempt; `python -m haulsim run <scenario> --modbus-replay FILE` replays it
  with no network for byte-identical output.
- Register layout and unit IDs: `docs/register_maps.md`.

## Two virtual machines on a host-only network

This is the recommended way to capture: the traffic crosses a real (virtual) network, and nothing leaves your computer.

```
+-------------------+      host-only network      +-------------------+
| VM A: plant       | <--------------------------> | VM B: capture     |
| simulator         |       e.g. 192.168.56.0/24   | HMI client +      |
|                   |                              | Wireshark / tshark|
+-------------------+                              +-------------------+
```

1. **Create a host-only network** in your hypervisor (VirtualBox: Host-only Network; VMware: Host-only / VMnet).
   Do not use *bridged* or *NAT with port forwarding* for this lab. Give each VM **only** a host-only adapter (no second
   adapter to a shared network) while the lab runs. Note the addresses, for example VM A `192.168.56.10`,
   VM B `192.168.56.20`.
2. **VM A, simulator:** install Python 3.11+, clone the repo, `pip install -e ".[dev]"`, then bind to the host-only
   address, not a wildcard:
   ```bash
   python -m haulsim live config/scenario_xl.yaml --speed 5 --modbus --modbus-host 192.168.56.10
   ```
   It prints a warning because the address is not loopback; that is expected. `0.0.0.0` is refused on purpose.
3. **Confirm what is listening** on VM A. Modbus must appear on the host-only address only:
   ```bash
   ss -ltn | grep -E ':(5020|8765)\b'        # Linux
   netstat -an | findstr "5020 8765"          # Windows
   ```
   The viewer and control API (port 8765) are bound to `127.0.0.1` only and must stay that way: they can inject faults
   and rewrite the site file without authentication.
4. **VM B, HMI and capture.** Run the HMI client from VM B against VM A and capture there:
   ```bash
   python lab/hmi_client.py --host 192.168.56.10 --source-ip ""      # normal traffic
   lab/capture.sh baseline <host-only interface> 5020                 # in a second terminal
   ```
   `hmi_client.py` refuses any host that is not loopback or a private range. Its default source address `127.0.0.2` only
   exists on a single machine, so on VM B pass `--source-ip ""` (or VM B's own host-only address). The address VM A sees
   for the HMI is then VM B's host-only address; use that wherever the docs say `127.0.0.2` (the allowlist learns it
   automatically; the Suricata and Zeek `HMI_HOSTS` need it set by hand).
5. **Analyse:** copy the `.pcapng` out, then
   ```bash
   python -m detections.network learn out/pcap/baseline.pcapng -o out/modbus_allowlist.json
   python -m detections.network check out/pcap/attack.pcapng --allowlist out/modbus_allowlist.json
   ```
   and open the capture in Wireshark: see `docs/security/wireshark_walkthrough.md`.

**Never** bridge this lab to a shared, work or production network, expose port 5020 to one, or point any lab tool at a
real device. Take a VM snapshot before experiments and revert after.

## Capturing on a single machine

`lab/capture.sh <name> lo 5020` (Linux) or `.\lab\capture.ps1 -Name <name>` (Windows, needs Wireshark with Npcap; loopback
traffic uses Npcap's loopback adapter). Both capture only `tcp port 5020`.

## hmi_client.py

Polls every gate, tower and crusher on a fixed interval and now and then sends a legitimate gate-open or crusher-start
command: the baseline traffic that captures and network detections are compared against. Use `--gates`, `--towers` and
`--crushers` to match the site (defaults match the XL site: 3, 12, 1).
