# HaulSim OT

A fictional autonomous haulage simulation ("Salt Lake Pit") built as a hands-on **OT/ICS security practice
environment**: a working mine to defend, with a reference architecture, labelled detection datasets, a Modbus TCP
layer you can capture in Wireshark, and attack scenarios with incident reports — all against the simulator's own
invented devices.

## Screenshots

<table>
<tr>
<td width="50%">

**3D viewer — the pit, live**
![3D viewer: pit overview with the live fleet/device dashboard](docs/images/3d_viewer_pit_overview.jpg)
</td>
<td width="50%">

**Following a truck**
![3D viewer: following HT-01 on the haul road, with its speed and status card](docs/images/3d_viewer_truck_follow.jpg)
</td>
</tr>
<tr>
<td width="50%">

**Processing plant**
![3D viewer: the processing plant, tanks and stacks](docs/images/3d_viewer_processing_plant.jpg)
</td>
<td width="50%">

**2D viewer — site map and live triggers**
![2D viewer: site map, device table and the Trigger event fault panel](docs/images/2d_viewer_site_map.jpg)
</td>
</tr>
</table>

## What this is, and is not

- **Is:** a deterministic, seeded simulation of haul trucks, comms towers, boom gates and a crusher, with fault
  injection, a Modbus TCP field-bus layer, seven telemetry detection rules and four network ones, and six attack
  scenarios each with a write-up. 97 tests, zero false positives on the baseline datasets.
- **Is not:** a model of any real mine, operator or vendor system. The site, devices, IDs and register map are
  invented. There is no vehicle dynamics, perception or positioning model. Real autonomous haulage fleets talk to
  their fleet management system over vendor wireless protocols, not Modbus — this lab uses Modbus for fixed plant
  only, by design, for its teaching value. See [docs/security/realism_notes.md](docs/security/realism_notes.md) for
  the full, honest list before you quote any result from it.
- **Ground rules.** The geography is loosely inspired by an open-pit gold mine in the WA Goldfields, but nothing here
  comes from site access or any real operator's systems, and no satellite imagery is stored in the repo. Everything
  stays simulated; see [SECURITY.md](SECURITY.md) for the network-isolation rules that go with that.

## Architecture

```mermaid
flowchart TB
  subgraph Z1["Z1 Enterprise IT"]
    ERP["Mine planning and ERP"]:::doc
  end
  subgraph Z2["Z2 OT DMZ"]
    HIST["Historian replica<br/>(stand-in: events.jsonl)"]:::stand
    JUMP["Remote access jump host"]:::doc
  end
  subgraph Z3["Z3 Operations control"]
    FMS["Fleet management and dispatch<br/>(sim: Dispatcher)"]:::sim
    HMI["SCADA / HMI<br/>(stand-in: lab HMI client)"]:::stand
    EWS["Engineering workstation"]:::doc
  end
  subgraph Z4["Z4 Fixed plant control"]
    CRU["CRUSHER-nn bin controller"]:::sim
    GATE["GATE-nn boom gate controllers"]:::sim
  end
  subgraph Z5["Z5 Field wireless"]
    TWR["TWR-nn comms towers"]:::sim
  end
  subgraph Z6["Z6 Mobile fleet"]
    HT["HT-nn truck onboard controllers"]:::sim
  end

  ERP <-->|"C1 reports and plans"| HIST
  HIST <-->|"C2 data replication"| FMS
  JUMP -->|"C3 remote access"| EWS
  JUMP -->|"C3 remote access"| HMI
  HMI <-->|"C4 Modbus TCP"| CRU
  HMI <-->|"C4 Modbus TCP"| GATE
  EWS -->|"C5 engineering and config"| CRU
  EWS -->|"C5 engineering and config"| GATE
  FMS <-->|"C6 dispatch and telemetry (backhaul)"| TWR
  TWR <-->|"C7 radio link, heartbeat"| HT
  HT -->|"C8 gate open request"| GATE
  FMS -->|"C9 dispatch to trucks"| HT

  classDef sim fill:#d4edda,stroke:#2e7d32,color:#111
  classDef stand fill:#fff3cd,stroke:#b58900,color:#111
  classDef doc fill:#eeeeee,stroke:#777777,stroke-dasharray: 4 3,color:#111
```

Green: simulated in this repo. Yellow: a reduced stand-in. Grey dashed: documentary only, modelled in the threat work
but not in code. Full write-up, every conduit's protocol, and the four open design questions:
[docs/security/architecture.md](docs/security/architecture.md).

## Five-minute quick start

Needs Python 3.11+.

```bash
python -m venv .venv && source .venv/bin/activate      # Windows: py -m venv .venv; .venv\Scripts\activate
pip install -e ".[dev]"
pytest                                                   # 97 passed
python tools/make_datasets.py --evaluate                 # labelled datasets + docs/security/detection_results.md
python -m haulsim live config/scenario_xl.yaml --speed 5 --modbus   # the lab, with Modbus TCP on
```

Then, in a second terminal, the normal HMI traffic:

```bash
python lab/hmi_client.py
```

Open `http://localhost:8765/viewer/3d.html` for the 3D viewer, or `/viewer/index.html` for the 2D one with the
**Trigger event** fault panel. `Makefile` wraps the common commands (`make test`, `make datasets`, `make lab`,
`make detect`, `make capture`); see it for the full list.

## Where to look

| Question | Start here |
|---|---|
| What does the simulator actually model? | [docs/PROJECT_OVERVIEW.md](docs/PROJECT_OVERVIEW.md) |
| What's the reference architecture? | [docs/security/architecture.md](docs/security/architecture.md) |
| What threats and risks does it cover? | [docs/security/threat_model.md](docs/security/threat_model.md), [risk_register.md](docs/security/risk_register.md) |
| Do the detections actually work? | [docs/security/detection_results.md](docs/security/detection_results.md) (generated) |
| What happened in each attack? | [docs/security/incidents/](docs/security/incidents/) |
| Full artefact list | [docs/security/INDEX.md](docs/security/INDEX.md) |
| The build plan this was built against | [docs/SECURITY_LAB_PLAN.md](docs/SECURITY_LAB_PLAN.md) |

## Layout

```
haulsim/            simulation core: trucks, devices, faults, the Modbus bridge, the live server and CLI
detections/         telemetry rules (R01-R09), network rules (N01-N04), scoring, labelled datasets
attacks/            the address guard and the dataset-mode attack journals (no live network client; see
                    docs/security/phase4_design_note.md for why)
lab/                the HMI client, capture scripts, the VM capture guide
viewer/             the 2D and 3D live viewers
config/             scenarios and site GeoJSON files
docs/               architecture, register map, the full security write-up (docs/security/)
tests/              97 tests, including the golden-output and determinism guards
```

`docs/PROJECT_OVERVIEW.md` has the full detail: the tick order, the truck state machine, the output event schema, and
a phase-by-phase log of what was built and why.

## Limits

Trucks follow the road graph at a speed set by edge limit, grade, load and small seeded noise; there is no vehicle
dynamics. One attack (`false_dump_permit`) has no telemetry-side detection yet — a stated gap, not an oversight. No
live wire-mode attack client is included (dataset-mode replay covers the same device effects and evidence without
one). Basemap tiles for the 2D viewer are not bundled; they load at runtime from a provider whose terms allow it.
