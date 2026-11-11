# Realism notes

A plain statement of what this lab does and does not represent, so no one mistakes it for a model of a real site.
Read it before quoting any result from the detection or attack work.

## What is realistic enough to learn from

- **The shape of the operation:** haul trucks cycle between pit faces, a crusher and dumps, through gates, over a road
  network, dispatched by a central system.
- **Dependence on communications:** trucks need a heartbeat through a tower and safe-stop when it is lost, so availability
  attacks on the radio network have visible operational effects.
- **Device behaviour as registers:** gates, towers and the crusher expose flat, register-like state
  (`docs/register_maps.md`), the way fixed-plant equipment does over Modbus.
- **Zones and conduits:** the reference architecture follows the IEC 62443 style of grouping assets and naming every path
  between groups.

## What is not realistic

| Area | What the lab does | What a real site differs in |
|---|---|---|
| **Truck link** | Truck heartbeat and telemetry exist today as events in a file. Phase 3 plans MQTT on loopback as an **open-protocol stand-in**. | Real autonomous haulage fleets talk to their fleet management system over site wireless using **vendor protocols**, not Modbus or MQTT. Results on the stand-in say nothing about those protocols. |
| **Fixed plant protocol** | Modbus TCP is planned for the crusher and gates only. | Plants use a mix of protocols and vendor systems; Modbus is a common, well-documented teaching protocol. |
| **Physics** | There is **no vehicle dynamics, perception or positioning model.** Trucks follow the road graph at a speed set by limit, grade, load and seeded noise. | Real trucks sense their surroundings, position themselves, and brake and steer with dynamics the lab does not have. |
| **Consequences** | A spoofed message changes what the dispatcher believes, not where a truck physically is. Safety and equipment consequences in the threat model are reasoning, not simulation. | A forged command can move real machinery. |
| **Authentication** | Devices have **no authentication or encryption.** | This is typical of classic Modbus, but here it is a **modelling choice** to keep the lab simple, not a claim that every real device is open. |
| **Scale and timing** | A handful of trucks, 1 s ticks, device snapshots every 10 s. | Larger fleets, different timing, many more data points. |
| **Enterprise and remote access** | The ERP, jump host, engineering workstation and historian are documentary or a stand-in (the event log). | Real systems have vendors, patching, accounts and processes the lab does not have. |
| **The site** | Invented roads, devices and IDs; loosely inspired by an open-pit gold mine in Western Australia, with no data from any real site. | Every real site differs. |
| **Detections** | Thresholds learned from short seeded baseline runs; faults injected at known times. | Real networks are noisier; baselines drift; attackers adapt. |

## Consequences for how to use the results

- A detection that works here shows a method, not a rate. Do not quote the numbers in `detection_results.md` as
  expected performance on a real site.
- A threat marked "Not modelled" is reasoning from general OT knowledge, and says so.
- Anything captured in Wireshark in this lab is lab traffic. It must not be described as representing any vendor's
  product or any operator's network.

## Safety rules that keep it honest

Everything stays simulated. Listeners bind to `127.0.0.1` by default; any other address must be an explicit setting, and
the lab is never to be bridged to a shared or production network. Nothing in the repo is taken from a real site, operator
or vendor system.
