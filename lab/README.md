# lab/

Lab tooling. Everything here stays on loopback or an isolated host-only network, and only ever talks to the simulated
devices. Capture scripts and the VM guide follow in Phase 3b.

## Run the plant over Modbus TCP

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

## hmi_client.py

Polls every gate, tower and crusher on a fixed interval and now and then sends a legitimate gate-open or crusher-start
command: the baseline traffic that captures and network detections are compared against. Use `--gates`, `--towers` and
`--crushers` to match the site (defaults match the XL site: 3, 12, 1).
