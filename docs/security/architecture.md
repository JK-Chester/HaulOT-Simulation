# Reference architecture: Salt Lake Pit (fictional)

Status: **draft for review** (Phase 2). The asset inventory, threat model, realism notes and risk register are not
written yet and will follow once this is agreed.

This is a fictional OT architecture for the simulated mine, written in the style of the IEC 62443 zone and conduit
model: assets are grouped into **zones** of similar trust and criticality, and every path between zones is a
**conduit** with a named protocol and direction. It gives the simulation something to defend. It does not describe any
real site, operator or vendor product.

## 1. How to read this

Each component carries one of three statuses, so the document never claims more than the code does.

| Mark | Meaning |
|---|---|
| **Simulated** | The simulator has code for it today (`haulsim/`). |
| **Stand-in** | Something in the lab plays its role in a reduced form, or is planned to (Phase 3). |
| **Documentary** | Part of the reference architecture only. Nothing simulates it. It exists so the threat model can reason about it. |

Protocols named for conduits are **illustrative** unless the status says Simulated. In particular, real autonomous
haulage fleets talk to their fleet management system over site wireless using vendor protocols; this lab uses an
open stand-in for that link (see section 5 and, later, `realism_notes.md`).

## 2. Diagram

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
    HMI["SCADA / HMI<br/>(stand-in: lab HMI client, Phase 3)"]:::stand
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

Green: simulated. Yellow: stand-in. Grey dashed: documentary only.

## 3. Zones

Security level targets (SL-T) below are **illustrative**, set to show the idea of graded protection. They are not the
result of a risk assessment and are not verified against the standard's requirements (`TODO: verify` against
IEC 62443-3-2 and 62443-3-3 before quoting them anywhere).

| Zone | Purpose | Assets | Status | Illustrative SL-T |
|---|---|---|---|---|
| Z1 Enterprise IT | Business systems: planning, reporting, email | Mine planning and ERP | Documentary | not set (out of OT scope) |
| Z2 OT DMZ | Break the direct path between IT and operations; host data and access that must cross | Historian replica, remote access jump host | Stand-in (historian) and documentary | 2 |
| Z3 Operations control | Run and watch the operation | Fleet management and dispatch server, SCADA/HMI, engineering workstation | Simulated (dispatcher), stand-in (HMI), documentary (engineering workstation) | 3 |
| Z4 Fixed plant control | Control fixed equipment in the plant and at the gates | `CRUSHER-nn`, `GATE-nn` | Simulated | 3 |
| Z5 Field wireless | Carry radio traffic between the fleet and the control network | `TWR-nn` comms towers | Simulated | 2 |
| Z6 Mobile fleet | Autonomous trucks and their onboard safety logic | `HT-nn` truck controllers | Simulated | 3 |

Why the zones are split this way:

- **Z5 and Z6 are separate** because the radio network and the vehicles fail in different ways and are exposed
  differently. A tower being down is an availability problem for the network; a truck that is spoofed is an integrity
  problem for the fleet. The simulator already models them as separate things (towers and trucks, with faults on each).
- **Z4 is separate from Z3** so that the plant devices speak only to named clients over a single conduit, rather
  than being reachable from anywhere in the control network.
- **Z2 exists** so that nothing in Z1 has a direct route into Z3 to Z6, and so that remote access ends at one
  monitored point.

## 4. Conduits

Direction is the direction of the data that matters most; most conduits carry traffic both ways.

| ID | Between | Protocol (illustrative unless Simulated) | Carries | Simulator component | Status |
|---|---|---|---|---|---|
| C1 | Z1 and Z2 | HTTPS or managed file transfer | Mine plans in, production reports out | none | Documentary |
| C2 | Z2 and Z3 | Database or OPC-style replication | Historian replication, one way for data going out | `out/events.jsonl` stands in for the historian feed | Stand-in |
| C3 | Z2 to Z3 | SSH or RDP through the jump host | Remote support and administration | none | Documentary |
| C4 | Z3 and Z4 | Modbus TCP | HMI polling and commands to the crusher and gates | `Device.snapshot()` and `handle_command()` exist; the Modbus adapter is Phase 3, register layout in `docs/register_maps.md` | Stand-in (planned) |
| C5 | Z3 to Z4 | Engineering and configuration protocol | Logic and setpoint changes | none; Phase 4 may use Modbus setpoint writes to represent it | Documentary |
| C6 | Z3 and Z5 | IP backhaul | Dispatch commands out, truck telemetry in | `truck_telemetry` and `dispatch` events (JSONL today) | Simulated (as events) |
| C7 | Z5 and Z6 | Site radio | Truck heartbeat and telemetry | `CommsTower.deliver_heartbeat()` with latency, packet loss and outage faults | Simulated |
| C8 | Z6 to Z4 | Radio, then gate controller | Truck request to open a gate | the simulator raises a gate open request when a truck wants to enter a gated road (`Simulation.can_enter`) | Simulated (simplified) |
| C9 | Z3 to Z6 | Via C6 and C7 | Routes and destinations | `Dispatcher` sends trucks to faces, dumps and the crusher, and reroutes around a stuck gate | Simulated |

Two conduits deserve a note because the simulator simplifies them:

- **C8 (gate requests).** In the simulator a truck's request goes straight to the gate with no network in between.
  Real sites vary in how this is done, so the zone placement here is a design choice for the lab, not a claim about
  real systems.
- **C6 and C7 (the truck link).** Today these exist only as events in a file, not as packets. Phase 3 plans an
  open-protocol stand-in (MQTT on loopback) so the link can be captured, and says so openly in the realism notes.

### Out-of-band lab control plane (not part of the site)

The live server (`python -m haulsim live`) exposes an HTTP API on `127.0.0.1:8765` that can inject faults, change
speed, restart the run and **rewrite the site file**. It has no authentication. It is a lab control surface, not a
conduit of the mine, and it must stay on loopback. It is recorded here so it is not mistaken for a real conduit or
forgotten when the lab is moved onto a host-only network.

## 5. Trust boundaries

| Boundary | Why it matters |
|---|---|
| Z1 to Z2 | The IT to OT edge. Nothing should cross it except through the DMZ. |
| Z2 to Z3 | Remote access and replicated data enter the control network here. |
| Z3 to Z4 | The last step before a command reaches equipment. Writes here have physical consequences (gates, crusher permit). |
| Z5 to Z6 | The radio edge. Anything that can speak on the radio can talk to a truck. |
| Z6 internal | The truck's own safe-stop logic is the last line of defence when the link is lost. In the simulator, a truck safe-stops when no heartbeat is acknowledged within `heartbeat_timeout_s`. |

## 6. What the simulator can and cannot show today

- **Can show:** availability faults on towers, gates, the crusher and a single truck's heartbeat (`tower_down`,
  `latency_spike`, `packet_loss`, `gate_stuck_closed`, `gate_stuck_open`, `heartbeat_drop`, `crusher_full`), with the
  fleet reacting through safe-stops and rerouting.
- **Cannot show yet:** anything on the network (no packets exist until Phase 3), and any integrity or command attack
  (Phase 4).
- **Never shown:** vehicle dynamics, perception and positioning, real vendor protocols, enterprise systems.

## 7. Open questions for review

1. **Gate controllers in Z4 or their own zone?** They are safety-relevant (interlock with vehicles). I put them with
   the crusher to keep the zone count at six; a separate "gate and access control" zone is a reasonable alternative.
2. **Should the HMI be in the OT DMZ's reach for remote support (C3), or only the engineering workstation?** I drew
   both, since remote support often needs to see the HMI.
3. **Is the stand-in historian (the event log) worth drawing as a zone member at all?** It is the only thing that links
   the detection work in Phase 1 to this architecture, so I kept it.
4. **Are the illustrative SL-T numbers helpful, or noise until verified?** They are easy to remove.
