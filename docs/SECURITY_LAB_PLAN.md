# HaulSim OT: security lab build plan (instructions for Claude Code)

## How to use this file

1. Save this file in the repo as `docs/SECURITY_LAB_PLAN.md`.
2. Open Claude Code in the repo root (`haulsim-skyline`).
3. Work **one phase per session**. Paste the prompt given at the end of each phase.
4. Do not start the next phase until the acceptance checks for the current one pass and you have committed.

The plan turns HaulSim OT from an operational simulator into an OT security practice environment. Each phase
closes one of the gaps below and produces one thing you can publish.

| Gap observed | Closed in |
|---|---|
| Tests not re-run, `.bak` files, repo not ready to publish | Phase 0 |
| Only logs exist, no detections built on them | Phase 1 |
| No architecture to defend (zones, control server, trust boundaries) | Phase 2 |
| No network traffic to capture in Wireshark | Phase 3 |
| Faults only (availability), no integrity attacks | Phase 4 |
| Protocol realism (real AHS trucks do not use Modbus) | Phases 2 and 3 |
| Effort weighted to visuals, little security evidence | Phase 5 |

---

## Standing rules for Claude Code (apply to every phase)

Read these before changing anything.

- **Inspect before you build.** This plan was written from `docs/PROJECT_OVERVIEW.md`, not from the code. Read the
  files named in each phase first. If the code differs from what this plan assumes, follow the code and say what
  differed.
- **Safety.** Everything stays simulated. Any network listener binds to `127.0.0.1` by default. A different bind
  address must be an explicit config value or flag, never a default. Never scan, connect to or send traffic to any
  address outside loopback or the configured host-only range.
- **Determinism.** Same seed must still give byte-identical `events.jsonl`. New adapters and attacks must draw
  randomness from the existing seeded sources and take time from the tick count, never the wall clock.
- **Do not break the baseline.** With no new flags or config, `python -m haulsim run config/scenario_baseline.yaml`
  must produce the same output as before the change. Add a regression test for this in Phase 0 and keep it green.
- **Fictional only.** No real mine names, operator names, vendor product names used as if modelled, or real
  coordinates beyond what is already in the repo.
- **Small commits.** One logical change per commit, tests passing at each commit.
- **Stop at the gate.** At the end of a phase, run the acceptance checks, report results, and stop. Do not start
  the next phase.
- **Leave the viewers alone** unless a phase says otherwise. No visual work in this plan.
- **Verify external facts.** For MITRE ATT&CK for ICS technique IDs, pymodbus APIs, Suricata and Zeek syntax,
  check the current official documentation rather than relying on memory. If you cannot check, mark the item
  `TODO: verify` instead of guessing.

---

## Phase 0: baseline and housekeeping

**Goal:** a clean, tested, publishable starting point.

Tasks

1. Run `pytest`. Record the pass count (SETUP.md expects 23). Fix any failures before anything else.
2. If the repo is not under git, run `git init` and make an initial commit of the current state.
3. Remove `viewer/3d.html.bak`, `.bak2`, `.bak3` (git history replaces them).
4. Add or update `.gitignore`: `.venv/`, `out/`, `__pycache__/`, `*.pcap`, `*.pcapng`, `.pytest_cache/`.
5. Add a **golden-output regression test**: run the baseline scenario with a fixed seed and short duration, hash
   the JSONL, and assert the hash. This protects determinism through every later phase.
6. Add a determinism test: two runs with the same seed give identical bytes; two different `--speed` values give
   identical bytes.
7. Create empty top-level folders with a one-line README each: `detections/`, `attacks/`, `lab/`, `docs/security/`.
8. Tag the commit `v0.1-baseline`.

Acceptance

- `pytest` green, including the two new tests.
- `git status` clean, no `.bak` files, tag exists.

Prompt to paste

> Read docs/SECURITY_LAB_PLAN.md. Follow the standing rules. Do Phase 0 only, then report the acceptance results
> and stop.

---

## Phase 1: detection engineering on the event log

**Goal:** working detections on `events.jsonl`, scored against ground truth. Needs no new simulator features.

Read first: `haulsim/output/jsonl.py`, `haulsim/faults.py`, a sample `out/events.jsonl`, and section 5 of the
overview for event types.

Tasks

1. **Labelled datasets.** Add `tools/make_datasets.py` that runs these scenarios with fixed seeds and writes to
   `out/datasets/`:
   - baseline (no faults), as the false-positive test
   - tower failure
   - one new scenario per remaining fault type (`packet_loss`, `gate_stuck_open`, `heartbeat_drop`,
     `crusher_full`), each with two or three fault windows
2. **Separate the answers from the evidence.** `fault_injected` and `fault_cleared` events are the ground truth.
   Write a splitter that produces:
   - `*.telemetry.jsonl`: everything a real monitoring system could see (those two event types removed)
   - `*.labels.jsonl`: only the ground-truth events
   Detections may read only the telemetry file.
3. **Detection package** in `detections/`:
   - `engine.py`: streams events, keeps per-source state, emits alerts as JSON
     (`ts`, `rule_id`, `severity`, `source`, `summary`, `evidence`)
   - one module per rule, each with a docstring covering what it detects, the logic, known false positives, and
     the response action
4. **Starter rules** (adjust field names to the real schema):
   - R01 tower outage: tower status `down`, or connected-truck count drops to zero while trucks are in range
   - R02 heartbeat loss cluster: several trucks safe-stop with `heartbeat_lost` near the same tower in a short window
   - R03 single-truck heartbeat loss: one truck loses heartbeat while neighbours on the same tower do not
     (points at the truck or a targeted action, not the tower)
   - R04 latency or packet-loss degradation: sustained values above a threshold derived from the baseline run
   - R05 gate anomaly: gate open with no open request, or closed with repeated requests and no movement
   - R06 crusher inconsistency: `full` state or high-level alarm that does not match recent dump events and fill trend
   - R07 fleet stall: fraction of trucks in `STOPPED_SAFE` above a threshold
5. **Scoring.** `detections/evaluate.py` compares alerts with labels and reports, per rule and per scenario,
   true positives, false positives, missed faults and time-to-detect. Write the table to
   `docs/security/detection_results.md`.
6. **CLI.** `python -m haulsim detect <telemetry.jsonl> [--rules R01,R02]`.
7. Tests: each rule fires on its scenario and stays silent on the baseline.

Acceptance

- Zero alerts on the baseline dataset.
- Every injected fault type is detected by at least one rule, with results in `detection_results.md`.
- Detections never open a labels file (enforce with a test).

Prompt to paste

> Read docs/SECURITY_LAB_PLAN.md. Follow the standing rules. Do Phase 1 only. Start by showing me the real event
> schema from a sample run and proposing any changes to the rule list before you write code.

---

## Phase 2: reference architecture and threat model (documents)

**Goal:** give the fictional site something to defend. Documentation only, no code beyond a diagram source.

Tasks

1. `docs/security/architecture.md`: a fictional reference architecture for Salt Lake Pit with zones and conduits
   in the IEC 62443 style. Suggested zones:
   - Enterprise IT
   - OT DMZ (historian replica, remote access jump host)
   - Operations control (fleet management/dispatch server, SCADA/HMI, engineering workstation)
   - Fixed plant control (crusher PLC, gate controllers)
   - Field wireless (comms towers, the radio link to trucks)
   - Mobile fleet (truck onboard controllers)
   List each conduit with its protocol, direction and which simulator component stands in for it.
   Include a Mermaid diagram.
2. `docs/security/asset_inventory.md`: every simulated device (`GATE-nn`, `TWR-nn`, `CRUSHER-nn`, `HT-nn`,
   dispatcher) with zone, function, interfaces, and consequence if lost or manipulated.
3. `docs/security/threat_model.md`: for each asset and conduit, the threats, the operational consequence
   (safety, production, equipment), existing safeguards in the sim (for example safe-stop on heartbeat loss), and
   candidate controls. Map each threat to a MITRE ATT&CK for ICS technique. **Verify every technique ID and name
   on attack.mitre.org; mark unverified ones `TODO: verify`.**
4. `docs/security/realism_notes.md`: a plain statement of what is and is not realistic. At minimum:
   - Real AHS fleets talk to a fleet management system over site wireless using vendor protocols. The lab uses
     Modbus TCP for fixed plant only, and an open protocol as a stand-in for the truck link.
   - There is no vehicle dynamics, perception or positioning model.
   - Devices have no authentication, which is typical of Modbus but is a modelling choice here.
5. `docs/security/risk_register.md`: a short table (ten to fifteen rows) with likelihood, consequence, rating,
   control, owner role. This is the artefact for GRC and audit readers.

Acceptance

- Every simulated device appears in the inventory and in at least one threat.
- Every threat row names a consequence and a control.
- No unverified ATT&CK IDs presented as fact.

Prompt to paste

> Read docs/SECURITY_LAB_PLAN.md. Follow the standing rules. Do Phase 2 only. Draft architecture.md and the
> Mermaid diagram first and stop for my review before writing the other documents.

---

## Phase 3: network layer (Modbus TCP, truck telemetry link, captures)

**Goal:** real packets on a wire you can open in Wireshark.

Read first: `docs/register_maps.md`, `haulsim/output/base.py`, each device's `snapshot()` and `handle_command`,
and `haulsim/live.py` to see how the paced loop runs.

Design constraints

- Modbus adapter is **off by default**, enabled by scenario config (`output: modbus:`) or `--modbus`.
- Default bind `127.0.0.1`, default port **5020** (502 needs elevated privileges). Both configurable.
- Pin the `pymodbus` version in `pyproject.toml` as an optional extra (`pip install -e ".[modbus]"`). Its API has
  changed between major versions, so read the docs for the pinned version before writing code.
- The network layer must not change simulation results. The golden-output test must still pass with the adapter
  enabled and no client connected.

Tasks

1. **Modbus server adapter** (`haulsim/output/modbus.py`): one unit ID per device, registers per
   `docs/register_maps.md`, refreshed from `snapshot()` each tick. Writes go through `handle_command` and are
   applied at the start of the next tick so ordering stays deterministic. Every accepted write emits a
   `modbus_write` event (unit, function code, address, value, client address).
2. **HMI/poller client** (`lab/hmi_client.py`): polls all devices on a fixed interval and sends occasional
   legitimate commands (for example gate open requests). This is the "normal" traffic baseline. Give it a fixed
   source port range or a second loopback address (`127.0.0.2` on Linux) so it is distinguishable from an attacker.
3. **Truck telemetry link (stand-in).** Publish truck heartbeat and telemetry over MQTT to a local broker
   (Mosquitto on loopback) through a second adapter. Document in `realism_notes.md` that this substitutes for a
   vendor wireless protocol. If MQTT adds too much scope, skip it and note the gap; Modbus is the priority.
4. **Capture tooling** (`lab/capture.sh` and a PowerShell equivalent): start `tcpdump` or `tshark` on the
   loopback or host-only interface with a filter for the lab ports, write to `out/pcap/<scenario>.pcapng`.
5. **VM guidance** (`lab/README.md`): how to run the simulator and HMI in one VM and Wireshark in another on a
   **host-only** network, how to set the bind address, and a warning never to bridge this to a shared network.
6. **Network detections** (`detections/network/`):
   - Suricata rules for Modbus write function codes (5, 6, 15, 16) from any source other than the HMI
   - a rule for Modbus function codes not used by the HMI at all (for example diagnostics)
   - a Zeek script or a `tshark`-based Python check that builds an allowlist of (client, unit, function, address)
     from a baseline capture and flags anything outside it
   Verify rule syntax against current Suricata and Zeek documentation and test each rule against a capture.
7. **Wireshark notes** (`docs/security/wireshark_walkthrough.md`): display filters used, what a normal poll
   cycle looks like, and annotated screenshots to be added by hand.
8. Tests: server starts and stops cleanly, a read returns the snapshot value, a write reaches `handle_command`,
   golden-output test still green.

Acceptance

- `python -m haulsim live config/scenario_xl.yaml --modbus` plus `lab/hmi_client.py` produces a capture that
  Wireshark decodes as Modbus/TCP with both reads and writes.
- Baseline capture triggers zero network alerts.
- Nothing listens on a non-loopback address unless explicitly configured.

Prompt to paste

> Read docs/SECURITY_LAB_PLAN.md. Follow the standing rules. Do Phase 3 only. First read register_maps.md,
> output/base.py and the device handle_command methods, then give me a short design note (how the server thread
> hands writes to the tick loop without breaking determinism) and wait for my approval.

---

## Phase 4: attack scenarios against the simulated devices

**Goal:** integrity and command attacks, not only availability faults, each with a detection and an incident
write-up. All targets are the lab's own simulated server on loopback or the host-only network.

Tasks

1. **Attack client** (`attacks/`): small scripts that refuse to run against any address outside loopback or an
   explicitly configured host-only range. Each takes a start time and duration so runs are repeatable.
2. **Scenarios** (pick those the register map supports):
   - A1 unauthorised gate command: a non-HMI client writes a gate open while a truck is approaching
   - A2 false dump permit: write that makes the crusher report `dump permitted` when it is full
   - A3 spoofed reporting: forged telemetry or heartbeat for one truck on the stand-in link, so the dispatcher
     believes a stopped truck is healthy (or the reverse)
   - A4 parameter tampering: change a setpoint or threshold register, then restore it
   - A5 replay: record a legitimate HMI command sequence and replay it out of context
   - A6 polling flood: excessive read requests to degrade the server (keep it short and local)
3. **Simulator-side equivalents.** For anything that cannot be done over the wire yet, add an attack type to the
   fault scheduler (for example `telemetry_spoof`) so it is reproducible from scenario YAML. Label these
   `attack_injected` / `attack_cleared` and route them to the labels file, never to telemetry.
4. **Fault versus attack pairs.** For at least two cases, build a fault and an attack that look similar in
   telemetry (for example `gate_stuck_open` versus an unauthorised open command) and show which evidence separates
   them (network source, write event, timing against requests). This is the most valuable finding in the project.
5. **Detections.** Extend Phases 1 and 3 so each attack is caught, and re-run the scoring table with attacks
   included.
6. **Incident reports** (`docs/security/incidents/A1.md` and so on), one page each: summary, timeline from the
   events and capture, how it was detected, operational impact, ATT&CK for ICS mapping (verified), and the
   control that would prevent or limit it, tied back to the risk register.

Acceptance

- Each attack runs from a single command and is reproducible with the same seed.
- Each attack has at least one detection, a capture and an incident report.
- Attack scripts fail closed when pointed at a non-lab address (test this).

Prompt to paste

> Read docs/SECURITY_LAB_PLAN.md. Follow the standing rules. Do Phase 4 only. Start by listing which of A1 to A6
> the current register map and adapters support, propose the address guard for the attack scripts, and wait for
> my approval before implementing.

---

## Phase 5: packaging for a public portfolio

**Goal:** a repo a hiring manager can understand in two minutes.

Tasks

1. Rewrite the top-level `README.md`: one-paragraph purpose, an honest "what this is and is not" section, the
   architecture diagram, a five-minute quick start, and links to the threat model, detection results and incident
   reports.
2. Add `docs/security/INDEX.md` listing every security artefact with one line each.
3. Add a `Makefile` or `tasks.py` with `make datasets`, `make detect`, `make lab`, `make capture`, `make test`.
4. Add a licence and a short `SECURITY.md` stating the lab is fictional, for defensive education, and must stay
   on an isolated network.
5. Add a GitHub Actions workflow that runs `pytest` on push.
6. Scan the repo for anything that should not be public: real site or employer names, personal paths, email
   addresses, large binaries, captures containing anything other than lab traffic.
7. Tag `v1.0`.

Acceptance

- A fresh clone followed by the README quick start works without extra steps.
- CI is green.
- The publication scan report is empty or every finding is resolved.

Prompt to paste

> Read docs/SECURITY_LAB_PLAN.md. Follow the standing rules. Do Phase 5 only, then give me the publication scan
> report.

---

## Suggested order and effort

| Phase | Depends on | Rough effort | Publishable output |
|---|---|---|---|
| 0 | none | 1 session | clean tagged repo |
| 1 | 0 | 2 to 3 sessions | detection rules and results table |
| 2 | 0 | 1 to 2 sessions | architecture, threat model, risk register |
| 3 | 0 (2 helps) | 3 to 4 sessions | Modbus captures, network rules, Wireshark walkthrough |
| 4 | 1 and 3 | 3 to 4 sessions | attack scenarios and incident reports |
| 5 | all | 1 session | public repo |

Phases 1 and 2 are independent, so they can be done in either order. Effort figures are estimates, not measured.

## Keeping Claude Code efficient

- Start each session with `/clear` and the phase prompt, so context holds only the current phase.
- Ask for a plan before code on Phases 3 and 4 (the prompts already do this).
- Add a `CLAUDE.md` in the repo root containing the standing rules above, so they apply even when you forget to
  paste them.
- After each phase, ask Claude Code to update `docs/PROJECT_OVERVIEW.md` so it stays the single source of truth.
- Review every diff yourself. You will be asked to explain this work in interviews.
