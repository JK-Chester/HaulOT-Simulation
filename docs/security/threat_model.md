# Threat model: Salt Lake Pit (fictional)

Threats against the assets in [asset_inventory.md](asset_inventory.md) and the conduits in
[architecture.md](architecture.md). Defensive and educational: each threat names what it would do at a real site, what
the lab shows today, how it would be detected, and which controls would reduce it.

## How to read this

- **Consequence** uses three categories: **Safety** (people, collisions, access), **Production** (haulage stops or slows),
  **Equipment** (damage). These are consequences at a real site. The simulator has **no physics**, so the "Lab today"
  column says what it actually shows.
- **Detect** names the Phase 1 rules (`R01` to `R07`, see `detections/README.md`) that would see it today, or says
  `none yet` where nothing does. Network detections are Phase 3; attack-specific ones Phase 4.
- **Attack ref** points to the Phase 4 scenarios in `docs/SECURITY_LAB_PLAN.md` (A1 to A6).
- **ATT&CK** gives MITRE ATT&CK for ICS technique IDs. See "Verification" at the end. The mapping of a technique to a
  threat is a judgement and is open to review; the IDs and names were checked against attack.mitre.org.

## Threats

### Gates (Z4)

| ID | Threat | Consequence | Lab today | Detect | Candidate controls | ATT&CK |
|---|---|---|---|---|---|---|
| TM-01 | **Unauthorised gate command.** A client other than the HMI writes "open" to a gate while a truck or person is near. Attack ref A1. | Safety, Production: access control and the vehicle interlock defeated | The gate refuses to close while `vehicle_present`; `gate_hold_open` is built (dataset mode, Phase 4) and physically holds the gate open | R05 (open with no vehicle), R08 (write from a client outside the allowlist), N01 on a capture | Allowlist Modbus clients at C4; block write function codes from anyone but the HMI; log and alarm every command with its source | T1692.001 Unauthorized Message: Command Message |
| TM-02 | **Gate held closed or denied.** Gate stuck closed, or commanded and kept closed. Matches the `gate_stuck_closed` fault. | Production: road blocked, trucks queue or reroute | `gate_stuck_closed` fault: trucks safe-stop (`gate_blocked`) or the dispatcher reroutes | R05 (self-reported fault only), R07 | Manual override and local operation; alternative routes; alarm on a gate that does not follow its command | T0814 Denial of Service, T1691.001 Block Operational Technology Message: Command Message |
| TM-03 | **Forged gate status.** Reporting says "closed" while the gate is open, or the reverse. | Safety, Production: operators and dispatch act on false state | Not modelled: the status the simulator reports is always the truth | none yet | Independent sensor or limit switch cross-checked against the reported state; signed or authenticated reporting | T1692.002 Unauthorized Message: Reporting Message, T0832 Manipulation of View |

### Crusher (Z4)

| ID | Threat | Consequence | Lab today | Detect | Candidate controls | ATT&CK |
|---|---|---|---|---|---|---|
| TM-04 | **False dump permit.** The crusher reports `dump_permitted` while full. Attack ref A2. | Equipment, Production: overfill, spill, blocked hopper | Permit follows level; `false_dump_permit` (Phase 4) is built and bypasses the true-level check | **None yet.** R06 flags a level jump with no matching dump, but nothing cross-checks the permit bit itself against the true level — a known, stated gap (see detection_results.md) | Second level sensor; permit computed from two independent sources; alarm when permit and level disagree | T1692.001 Unauthorized Message: Command Message, T1692.002 Unauthorized Message: Reporting Message |
| TM-05 | **False full or false level.** Crusher reports full (or a wrong level) with no cause. Matches `crusher_full`. | Production: dumps blocked, trucks queue | `crusher_full` fault: level jumps to 100 and the permit drops to 0 | R06 | Cross-check level against dump events and a second sensor; operator confirmation before long holds | T1692.002 Unauthorized Message: Reporting Message |
| TM-06 | **Parameter and threshold tampering.** Setpoints or alarm thresholds changed (for example the high-level threshold), then restored. Attack ref A4. | Equipment, Safety: alarms no longer fire when they should | Thresholds are fixed in the scenario; `setpoint_tamper` (Phase 4, dataset mode) writes the crusher's one writable holding register and restores it | R08 (the write itself, from an unlisted client); nothing yet reads the restored value back to confirm it matches the original | Write allowlist and change control for parameters; configuration integrity checks; alarm on any parameter change | T0836 Modify Parameter, T0838 Modify Alarm Settings |

### Comms towers and radio link (Z5, C6, C7)

| ID | Threat | Consequence | Lab today | Detect | Candidate controls | ATT&CK |
|---|---|---|---|---|---|---|
| TM-07 | **Tower outage.** A tower stops serving, through failure or attack. Matches `tower_down`. | Production, Safety: trucks it alone covers safe-stop | `tower_down` fault: affected trucks safe-stop on heartbeat loss, then recover | R01, R02, R07 | Overlapping coverage; redundant backhaul and power; spares | T0814 Denial of Service |
| TM-08 | **Radio degradation or interference.** Latency or packet loss raised on a tower or the radio path. Matches `latency_spike` and `packet_loss`. | Production: heartbeats time out, trucks stop | Both faults exist; packet loss alone does not stop trucks | R04 (sees both), R02 | Spectrum monitoring; backup channel; alarm on sustained degradation | T1695 Block Communications (closest fit; the page does not name jamming) |
| TM-09 | **Rogue tower or rogue master on the radio.** A device impersonates the network or the control server to trucks. | Safety, Production: false commands, trucks diverted or stopped | Not modelled: the simulator has no radio authentication, a modelling choice | none yet | Mutual authentication and encryption on the radio link; rogue device detection | T0848 Rogue Master, T0860 Wireless Compromise |
| TM-10 | **Radio eavesdropping.** Fleet traffic captured over the air. | Production (disclosure), enables TM-12 and TM-13 | No packets exist until Phase 3 | none (passive) | Link encryption; limit what the link reveals | T0887 Wireless Sniffing |

### Trucks and dispatch (Z6, Z3)

| ID | Threat | Consequence | Lab today | Detect | Candidate controls | ATT&CK |
|---|---|---|---|---|---|---|
| TM-11 | **Heartbeat suppression for one truck.** One truck's heartbeat is blocked so it safe-stops. Matches `heartbeat_drop`. | Production: truck taken out; safe-stop is fail-safe | `heartbeat_drop` fault: truck safe-stops after the timeout | R03 | Authenticated heartbeat; anomaly checks per truck; fast recovery procedure | T1691.002 Block Operational Technology Message: Reporting Message |
| TM-12 | **Spoofed truck reporting.** Forged telemetry or heartbeat so dispatch believes a stopped truck is healthy, or a healthy one stopped. Attack ref A3. | Safety, Production: other trucks routed behind a stopped one; false capacity | The simulator's own physics is not affected by forged data, so effects stay in the dispatcher's view; `telemetry_spoof` (Phase 4) is built and freezes a truck's reported position and speed | R09, when the truck is moving at the moment the spoof starts; a spoof begun while stationary leaves no visible inconsistency | Sign telemetry; cross-check position against other sources; sanity limits on reported movement | T1692.002 Unauthorized Message: Reporting Message, T0832 Manipulation of View |
| TM-13 | **Spoofed dispatch command.** Forged route or destination sent to a truck. | Safety, Production: truck sent to a closed area or into a blocked road | Not modelled: dispatch is an internal call | none yet | Authenticate dispatch commands; onboard sanity checks against the allowed map | T1692.001 Unauthorized Message: Command Message |
| TM-23 | **Truck controller firmware or software tampering.** | Safety: undermines the truck's last line of defence | Not modelled | none | Signed firmware; secure boot; change control and inventory | T1693 Modify Firmware (name checked on the technique list; description not read) |

### Control network (Z3, Z2, Z1; C1 to C5)

| ID | Threat | Consequence | Lab today | Detect | Candidate controls | ATT&CK |
|---|---|---|---|---|---|---|
| TM-14 | **Fleet management server compromise through remote access.** Stolen or reused credentials reach the dispatch server. | Safety, Production: control of the whole fleet | Not modelled (remote access is documentary) | none | MFA and session recording on the jump host; least privilege; segmentation | T0822 External Remote Services, T0859 Valid Accounts |
| TM-15 | **Loss of view.** The telemetry feed or HMI is blocked so operators cannot see the fleet or plant. | Safety, Production: problems go unseen | A tower outage already removes truck telemetry for affected trucks | R07 (consequence); R01 to R04 for the cause | Redundant feeds; alarm on missing data; local displays | T0815 Denial of View, T1691.002 Block Operational Technology Message: Reporting Message |
| TM-16 | **Rogue Modbus client or replay.** A non-HMI host talks to plant devices, or recorded HMI commands are replayed out of context. Attack refs A1, A5. | Safety, Production, Equipment | `command_replay` (Phase 4, dataset mode) is built | R08 and N01 (the write itself); nothing yet checks timing against a real prior request, so a replay that reuses a plausible moment is only caught by the client-address evidence | Client allowlist; function-code and address allowlist; sequence and timing checks | T0848 Rogue Master, T1692.001 Unauthorized Message: Command Message, T0830 Adversary-in-the-Middle |
| TM-17 | **Polling flood on plant controllers.** Excess read requests slow or stall a device. Attack ref A6. | Production: plant visibility and control degraded | `polling_flood` is modelled on the network side only (it never reaches the simulation: the bridge answers reads from a cached copy of device state, by design) | N04 (request rate far above the baseline) | Rate limiting at the conduit; device-side request limits | T0814 Denial of Service |
| TM-18 | **Engineering workstation misuse.** Logic or configuration changed on plant controllers. | Equipment, Safety: lasting changes | Not modelled | none | Restricted engineering access; change approval; configuration baselines and diffs | T0889 Modify Program, T0836 Modify Parameter |
| TM-19 | **Alarm suppression.** Alarms hidden or disabled so operators miss a critical condition. | Safety, Equipment: overfill or fault unnoticed | The simulator raises an `alarm` event for the crusher high level | none yet | Independent alarm path; alarm configuration audit; alert on alarm setting changes | T0878 Alarm Suppression, T0838 Modify Alarm Settings |
| TM-20 | **Log and evidence tampering.** Records of an incident altered or deleted. | Production (investigation): cause cannot be established | The event log is a plain file | none | Write-once or forwarded logs; integrity hashes; separate log custody | T0872 Indicator Removal on Host |
| TM-22 | **IT to OT path.** A compromise in enterprise IT or the replicated data path reaches operations. | Production, Safety | Not modelled | none | DMZ with no direct route; one-way replication where possible; separate credentials | T0859 Valid Accounts |

### Lab plane

| ID | Threat | Consequence | Lab today | Detect | Candidate controls | ATT&CK |
|---|---|---|---|---|---|---|
| TM-21 | **Lab control API abuse.** The unauthenticated live API (injects faults, rewrites the site file) is reachable from another host. | Lab integrity only | Binds to `127.0.0.1` | none | Keep on loopback; do not bridge the lab network; add authentication before any wider use | no mapping (lab-only surface) |

## Existing safeguards in the simulator

- **Safe-stop on heartbeat loss:** a truck stops if no heartbeat is acknowledged within `heartbeat_timeout_s`. Fail-safe,
  but it also makes heartbeat suppression a denial-of-service lever (TM-11, TM-07, TM-08).
- **Minimum gap and queue spacing** keep trucks apart on shared roads.
- **Gate interlock:** a gate refuses to close while a vehicle is present.
- **Crusher permit:** dumps are refused when the bin is full.
- **Dispatcher rerouting** around a stuck gate when another route exists.

None of these authenticate who asked. That is a deliberate lab choice (see [realism_notes.md](realism_notes.md)).

## Verification of ATT&CK for ICS references

Checked on attack.mitre.org on 2026-11-11 against the technique list at <https://attack.mitre.org/techniques/ics/>. The
current list includes the newer IDs `T1691` (Block Operational Technology Message), `T1692` (Unauthorized Message) and
`T1695` (Block Communications); older IDs such as `T0855` do not appear on it, so use these.

| ID | Name | Check |
|---|---|---|
| T1692, T1692.001, T1692.002 | Unauthorized Message; Command Message; Reporting Message | technique page read |
| T1691, T1691.001, T1691.002 | Block Operational Technology Message; Command Message; Reporting Message | technique page read |
| T1695 | Block Communications | technique page read |
| T0814 | Denial of Service | technique page read |
| T0815 | Denial of View | technique page read |
| T0822 | External Remote Services | technique page read |
| T0830 | Adversary-in-the-Middle | technique page read |
| T0832 | Manipulation of View | technique page read |
| T0836 | Modify Parameter | technique page read |
| T0838 | Modify Alarm Settings | technique page read |
| T0848 | Rogue Master | technique page read |
| T0859 | Valid Accounts | technique page read |
| T0860 | Wireless Compromise | technique page read |
| T0872 | Indicator Removal on Host | technique page read |
| T0878 | Alarm Suppression | technique page read |
| T0887 | Wireless Sniffing | technique page read |
| T0889 | Modify Program | technique page read |
| T1693 | Modify Firmware | name and ID on the technique list only; description not read (`TODO: verify` the fit) |
| T0828, T0879, T0880 | Loss of Productivity and Revenue; Damage to Property; Loss of Safety | name and ID on the technique list only; not used in the tables above, listed for the risk register's consequence wording |

Open to review: T1695 is the closest fit for radio degradation, but its page does not mention jamming; and the
mapping of each technique to each threat is my reading, not an official one.
