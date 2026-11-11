# Security artefact index

Every security artefact in this repository, one line each. Generated files say so; everything else is hand-written.

| Artefact | What it is |
|---|---|
| [architecture.md](architecture.md) | Reference architecture: six zones, nine conduits, trust boundaries, Mermaid diagram |
| [asset_inventory.md](asset_inventory.md) | Every simulated and documentary asset: zone, interfaces, consequences, threat IDs |
| [threat_model.md](threat_model.md) | 23 threats (`TM-01` to `TM-23`), safeguards, candidate controls, verified ATT&CK for ICS mapping |
| [realism_notes.md](realism_notes.md) | What is and is not realistic about the lab — read before quoting any result |
| [risk_register.md](risk_register.md) | 14 rated risks with a control and an owner role |
| [phase3_design_note.md](phase3_design_note.md) | Design of the Modbus layer: deterministic hand-off, register mapping |
| [wireshark_walkthrough.md](wireshark_walkthrough.md) | Reading the lab's Modbus/TCP traffic in Wireshark; display filters |
| [phase4_design_note.md](phase4_design_note.md) | Attack scope, the address guard, the dataset-mode (no live network client) design |
| [detection_results.md](detection_results.md) | *Generated.* Scoring of rules R01–R09 and N01–N04 against labelled fault and attack datasets |
| [incidents/](incidents/) | One report per Phase 4 attack: timeline, detection, impact, control, ATT&CK mapping |

Code that implements the above: `detections/` (rules, scoring, network checks), `attacks/` (the address guard and the
dataset-mode attack journals), `lab/` (the HMI client and capture scripts), `haulsim/output/modbus.py` (the Modbus
bridge). `docs/SECURITY_LAB_PLAN.md` is the build plan these were built against; `CLAUDE.md` holds its standing rules.
