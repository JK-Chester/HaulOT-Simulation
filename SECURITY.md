# Security

HaulSim OT is a **fictional** simulation of an autonomous haulage mine, built for **defensive OT/ICS security
education and practice**. It does not model, connect to, or take data from any real mine, operator or vendor system.
See [docs/security/realism_notes.md](docs/security/realism_notes.md) for exactly what is and is not realistic about it.

## Scope

- Everything here — the simulator, the Modbus server, the HMI client, the attack tooling, the datasets — targets
  **only the simulator's own fictional devices**.
- Network listeners (the Modbus bridge, the live viewer's HTTP API) bind to `127.0.0.1` by default. A different bind
  address must be an explicit flag (`--modbus-host`); the code refuses wildcard addresses (`0.0.0.0`, `::`)
  outright, and prints a warning for anything else that isn't loopback.
- `attacks/common.py` is an address guard: anything built on it must fail closed against any target that is not
  loopback or an explicitly named private (RFC 1918) network. See `docs/security/phase4_design_note.md` for why no
  live network attack client is included in this repository.
- **Keep this lab on an isolated or host-only network.** Never bridge it to a shared, work, or production network,
  and never point any tool here at a real device. `lab/README.md` covers a safe two-VM, host-only setup for capturing
  traffic.

## Reporting a problem

This is an educational project with no production deployment and no users' data to protect. If you find a way the
guard in `attacks/common.py` could be bypassed, or a listener could bind more broadly than documented, please open an
issue describing it — that is itself a useful finding for a project like this one.
