# Risk register: Salt Lake Pit (fictional)

A short register for GRC and audit readers. It turns the threats in [threat_model.md](threat_model.md) into rated risks
with a control and an owner role.

**These ratings are qualitative judgements for an exercise.** They are not measured, not derived from incident data and
not a risk assessment of any real site. Rating = likelihood x consequence on the matrix below.

| | Consequence: Low | Medium | High | Critical |
|---|---|---|---|---|
| **Likelihood: High** | Medium | High | High | Critical |
| **Medium** | Low | Medium | High | High |
| **Low** | Low | Low | Medium | Medium |

Consequence wording follows the ATT&CK for ICS impact names: Loss of Safety (T0880), Damage to Property (T0879), Loss of
Productivity and Revenue (T0828). Names checked on the technique list; descriptions not read.

| ID | Risk | Threat | Likelihood | Consequence | Rating | Control (target state) | Owner role |
|---|---|---|---|---|---|---|---|
| RR-01 | A rogue or unauthorised host issues commands to plant devices (gate open, crusher start/stop) | TM-01, TM-16 | Medium | Critical (Loss of Safety) | High | Client and function-code allowlist at the plant conduit; every command logged with its source and alarmed when unexpected | OT security lead |
| RR-02 | A tower outage stops part of the fleet | TM-07 | Medium | Medium (Loss of Productivity and Revenue) | Medium | Overlapping coverage, redundant backhaul and power, spares; detect and respond to outage (R01, R02) | Telecom engineer |
| RR-03 | Radio degradation or interference slows or stops haulage | TM-08 | Medium | Medium | Medium | Spectrum monitoring, backup channel, degradation alarm (R04) | Telecom engineer |
| RR-04 | A single truck is taken out by targeted heartbeat suppression | TM-11 | Low | Low | Low | Authenticated heartbeat, per-truck anomaly alerting (R03), recovery procedure | Operations manager |
| RR-05 | Forged truck reporting misleads dispatch | TM-12 | Low | Critical (Loss of Safety) | Medium | Signed telemetry, independent position cross-check, sanity limits on reported movement | OT security lead |
| RR-06 | Forged dispatch command diverts a truck | TM-13 | Low | High | Medium | Authenticated dispatch, onboard checks against the allowed map | Operations manager |
| RR-07 | False crusher permit or level causes overfill or a stoppage | TM-04, TM-05 | Medium | High (Damage to Property) | High | Second level sensor, permit from two sources, alert when level and deliveries disagree (R06) | Plant engineer |
| RR-08 | Alarm thresholds or parameters are tampered with | TM-06, TM-19 | Low | High | Medium | Write allowlist, change control, configuration baselines, alert on any parameter change | Plant engineer |
| RR-09 | Fleet management server is compromised through remote access | TM-14, TM-22 | Medium | Critical | High | MFA and session recording at the jump host, least privilege, no direct IT to OT route | IT security lead |
| RR-10 | A gate is held closed or forged to hide its state | TM-02, TM-03 | Medium | Medium | Medium | Manual override, independent gate sensor, alert when a gate does not follow its command (R05) | Site engineering lead |
| RR-11 | Operators lose view of the fleet or plant | TM-15 | Medium | High | High | Redundant feeds, alarm on missing data, local displays; fleet-stall alert (R07) | Operations manager |
| RR-12 | Polling flood degrades plant controllers | TM-17 | Low | Medium | Low | Rate limiting at the conduit, device-side request limits | OT security lead |
| RR-13 | Incident evidence is altered or deleted | TM-20 | Low | Medium | Low | Forward logs off the device, integrity hashes, separate log custody | IT security lead |
| RR-14 | The unauthenticated lab API is exposed beyond loopback | TM-21 | Low | Low (lab only) | Low | Keep on loopback, never bridge the lab network, add authentication before wider use | Lab owner |

## Notes

- **Residual risk is not shown.** Controls are targets; none is claimed to be in place. Several are only partly detectable
  today (see the Detect column of the threat model).
- **Likelihood is the weakest column.** With no incident data, it reflects how exposed the asset is in the reference
  architecture and how simple the attack is, not a measured frequency.
- Detections cited here are the Phase 1 rules and their results in `detection_results.md`; they were scored on availability
  faults only, so none is yet shown to catch an integrity attack.
