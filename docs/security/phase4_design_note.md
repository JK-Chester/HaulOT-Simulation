# Phase 4 design note: attack scenarios (draft for approval)

Nothing in Phase 4 is built yet. This note says which of the plan's scenarios A1 to A6 the current register map and adapters
support, proposes the address guard for the attack scripts, and lists the decisions I need. It is based on the register map,
the devices, the Modbus bridge and the Phase 1 to 3 detections.

## 1. What each scenario can do today

| | Scenario | Wire (Modbus) today? | What it would do in the simulator | Gap |
|---|---|---|---|---|
| A1 | Unauthorised gate command | **Yes.** Gate `cmd_open` coil, FC 5 or 15, from a non-HMI client | A single write opens the gate for only about 10 s (`gate_hold_open_s`), so an attacker has to **repeat** it to hold a gate open. A close is refused while a vehicle is present. Same door for the crusher `running` coil (stop) | none |
| A2 | False dump permit | **No.** `dump_permitted` is a read-only discrete input computed from the true level; the only writable crusher point is `running` | Nothing physical: trucks consult the true crusher state, not the register | Needs a simulator-side attack type (`false_dump_permit`) that reports permit 1 while full and lets trucks dump into a full bin |
| A3 | Spoofed truck reporting | **No.** The truck link is the deferred MQTT stand-in; there is no truck wire protocol | The dispatcher and trucks use true state, so a forgery only changes what a **monitor** sees | Simulator-side attack type (`telemetry_spoof`) that alters the emitted telemetry for one truck |
| A4 | Parameter tampering | **No.** Every register is read-only in the current map | Changes the crusher's high-level alarm threshold | Needs **one new writable holding register** (see section 3) |
| A5 | Replay | **Yes.** Replay a recorded HMI write sequence from another host | Identical in effect to A1 from a different source | In the lab the legitimate HMI also writes with no truck present, so a replayed command is distinguishable only by **source address and timing**, not by content |
| A6 | Polling flood | **Yes.** Many read requests | **No effect on the simulation, by design:** reads are answered from a register copy, never from live devices. A write flood only fills the bounded queue (10 000), after which the server answers "busy" | The only measurable effect is on the Modbus server's own response time |

Two honest findings follow. First, **only A1, A5 and A6 are real network attacks today**; A2 and A3 can exist only as
simulator-side attack types, and A4 needs a small map change. Second, the bridge's isolation (reads never touch devices)
is exactly why A6 cannot disturb the tick loop.

## 2. Address guard for the attack scripts

All attack scripts go through one module, `attacks/common.py`, and cannot open a connection any other way. It fails
**closed**: any doubt means exit code 2 before a single packet is sent.

- **Literal IP addresses only.** No hostnames, so there is no DNS lookup to be redirected.
- **Allowed targets:** loopback (`127.0.0.0/8`, `::1`), plus **private (RFC 1918) addresses only when they fall inside a
  network the operator names explicitly** with `--allow-net 192.168.56.0/24`. The named network must itself be private; a
  public range given to `--allow-net` is refused.
- **Always refused:** `0.0.0.0`, `::`, broadcast, multicast, link-local, and any public address, whatever the flags say.
- **No default target.** `--target` is required.
- **Fixed ports:** the lab Modbus port (default 5020), overridable only by flag.
- **Bounded:** every attack needs `--start-at` and `--duration`; durations and request rates have hard ceilings so
  nothing runs unattended or floods for long.
- **A banner** states the target, the window and that this is the simulated lab.
- **Tested:** a public address, a hostname, `0.0.0.0`, a private address outside the allowed network, and a malformed
  address must each fail closed with no connection attempted.

## 3. The one register-map change (for A4)

Add a single writable holding register: **crusher unit 101, holding address 0, `high_level_setpoint_pct`** (scaled x10,
function 6 or 16), which sets the bin's high-level alarm threshold through a new `handle_command("set_high_level", value)`
(bounded to a sane range). The attack lowers it, then restores it.

- It is **not** added to `snapshot()`. That would change the baseline JSONL and break the golden-output test; the bridge
  reads the attribute directly instead. A tampered threshold is therefore visible in telemetry only through the alarm
  events and the `modbus_write` event, which is also a realistic limit of a monitor that cannot read configuration.
- It updates `docs/register_maps.md` and the Suricata note that said every holding register is read-only.

## 4. Reproducible runs: two modes from one definition

Wire attacks depend on real timing, so I would give each attack **one definition** and two ways to run it:

1. **Dataset mode (deterministic, no network).** The attack generates a **journal** of writes at fixed ticks
   (a pure function of attack type, start, duration and seed) and the simulator replays it through the existing
   `--modbus-replay`. Same seed gives byte-identical events. This is what the scoring uses.
2. **Wire mode (real packets).** The same attack, run over TCP against the live lab, for captures, Wireshark and the network
   rules.

Labels: `attack_injected` and `attack_cleared` join `fault_injected` and `fault_cleared` in the ground-truth set
(`detections/schema.py`), so the existing splitter moves them to the labels file and the engine refuses them in telemetry.
Simulator-side attacks (A2, A3) are scheduled from scenario YAML like faults, as the plan says.

## 5. Fault versus attack pairs

The plan asks for at least two. Both are natural here:

| Pair | Looks alike because | Evidence that separates them |
|---|---|---|
| `gate_stuck_open` fault vs **A1 hold-open** | gate open, no vehicle | the fault reports `fault_code` 2 and state `fault`; the attack leaves `fault_code` 0, shows a **`modbus_write` from a non-HMI source**, and the gate closes within about 10 s when the writes stop |
| `crusher_full` fault vs **A1 crusher stop** | crusher full, dumps blocked, trucks queue | the fault pins the level at 100 instantly with no fill trend and no write; the attack shows a `modbus_write` stop, then a **gradual** fill from dumps |

## 6. Detections to add (Phases 1 and 3 extended)

- **R08** a `modbus_write` from a client address that was never seen in the baseline telemetry (A1, A4, A5).
- **R09** truck telemetry whose reported speed does not match its reported movement, or whose heartbeat sequence stalls
  (A3).
- **R10** a dump recorded while the crusher reports full (A2).
- **R06 extension** a high-level alarm at a level below the baseline threshold (A4).
- **N04** a request-rate rule in the network checker (A6).
- The scoring table gains attack datasets and a fault-versus-attack comparison.

## 7. Decisions I need

1. **Scope.** My recommendation: A1 (gates and crusher stop), A4, A5 and A6 on the wire; A2 and A3 as simulator-side
   attack types, **labelled as such** in the results. Alternatively drop A2, which has the weakest operational meaning.
2. **The register-map change** in section 3.
3. **The address guard** in section 2, especially "private ranges only with an explicit `--allow-net`".
4. **The two-mode design** in section 4.
5. **The two fault-versus-attack pairs** in section 5.
6. **Phasing, as before:** 4a attacks, guard, simulator-side attack types, labels and datasets; 4b detections and scoring
   including the fault-versus-attack comparison; 4c incident reports (`docs/security/incidents/A1.md` and so on) tied back to
   the risk register.

## 8. Limits to state in the write-ups

The truck link is not on a wire, so A3 is a monitor-side forgery, not a network attack. Attacks that need a path between
two hosts (A5 replay from a different address) are proven with addresses on the lab network, not by defeating real
network controls. None of the results is evidence about any real site or vendor system.
