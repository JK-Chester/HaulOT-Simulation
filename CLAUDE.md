# HaulSim OT: rules for Claude Code

Build plan: docs/SECURITY_LAB_PLAN.md. Work one phase per session and stop at the end of each phase.

- **Inspect before you build.** Read the files a phase names first. If the code differs from the plan, follow the
  code and say what differed.
- **Safety.** Everything stays simulated. Network listeners bind to 127.0.0.1 by default; any other address must be
  an explicit config value or flag. Never scan, connect to or send traffic outside loopback or the configured
  host-only range.
- **Determinism.** The same seed must give byte-identical events.jsonl. Use the existing seeded randomness and the
  tick count for time, never the wall clock. tests/test_golden.py guards this.
- **Do not break the baseline.** With no new flags or config, the baseline scenario output must not change.
- **Fictional only.** No real mine, operator or vendor names, and no real coordinates beyond what is in the repo.
- **Small commits**, tests passing at each one.
- **Leave the viewers alone** unless a phase says otherwise.
- **Verify external facts** (MITRE ATT&CK for ICS IDs, pymodbus, Suricata, Zeek syntax) against current official
  docs; otherwise mark `TODO: verify`.
- After each phase, update docs/PROJECT_OVERVIEW.md.
