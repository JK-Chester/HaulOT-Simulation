"""CLI: python -m haulsim run <scenario.yaml> | validate-graph <site.geojson> | detect <telemetry.jsonl>."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .graph import GraphError, read_geojson, validate


def _modbus_flags(p: argparse.ArgumentParser) -> None:
    p.add_argument("--modbus", action="store_true", help="serve the plant devices over Modbus TCP (needs a paced run)")
    p.add_argument("--modbus-host", default="127.0.0.1", help="address to bind (default: loopback)")
    p.add_argument("--modbus-port", type=int, default=5020, help="port to bind (default: 5020)")
    p.add_argument("--modbus-journal", help="append every Modbus write attempt to this JSONL file")
    p.add_argument("--modbus-replay", help="re-apply a journal at the recorded ticks, with no network")


def _bridge(a, speed: float):
    """The Modbus bridge asked for on the command line, or None. Raises ValueError on an unsafe combination."""
    if not (a.modbus or a.modbus_replay):
        return None
    from .output.modbus import FieldbusBridge
    if a.modbus and a.modbus_replay:
        raise ValueError("--modbus and --modbus-replay cannot be combined")
    if a.modbus and speed <= 0:
        raise ValueError("--modbus needs a paced run: give --speed above 0 (at speed 0 the run ends in seconds)")
    b = FieldbusBridge(a.modbus_host, a.modbus_port, journal=a.modbus_journal, replay=a.modbus_replay,
                       serve=a.modbus)
    if b.exposed and a.modbus:
        print(f"warning: Modbus bound to {a.modbus_host}, not loopback. Use an isolated host-only network only.",
              file=sys.stderr)
    return b


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="haulsim", description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="run a scenario and write JSON Lines events")
    r.add_argument("scenario")
    r.add_argument("--out", help="events file (default: scenario 'output')")
    r.add_argument("--seed", type=int)
    r.add_argument("--speed", type=float, help="sim seconds per real second; 0 = unthrottled")
    r.add_argument("--duration", type=float, help="override duration_s")
    r.add_argument("--quiet", action="store_true", help="do not echo events to stdout")
    _modbus_flags(r)
    lv = sub.add_parser("live", help="run paced and serve the viewer with manual fault triggers")
    lv.add_argument("scenario")
    lv.add_argument("--port", type=int, default=8765)
    lv.add_argument("--speed", type=float, default=20, help="sim seconds per real second")
    lv.add_argument("--seed", type=int)
    lv.add_argument("--hours", type=float, help="stop the server after this many hours (default: run until stopped)")
    lv.add_argument("--site", help="road graph GeoJSON to use instead of the scenario's")
    _modbus_flags(lv)
    ns = sub.add_parser("new-site", help="write a small starter site around a lat/lon")
    ns.add_argument("lat", type=float)
    ns.add_argument("lon", type=float)
    ns.add_argument("--out", default="config/new_site.geojson")
    ns.add_argument("--force", action="store_true", help="overwrite an existing file")
    v = sub.add_parser("validate-graph", help="check a road graph GeoJSON file")
    v.add_argument("geojson")
    d = sub.add_parser("detect", help="run the detection rules over a telemetry file and print alerts as JSON Lines")
    d.add_argument("telemetry", help="telemetry JSONL (not the full event log: ground-truth events are refused)")
    d.add_argument("--rules", help="comma-separated rule ids, e.g. R01,R02 (default: all)")
    d.add_argument("--profile", help="baseline profile JSON (default: detections/baseline_profile.json)")
    a = ap.parse_args(argv)

    if a.cmd == "detect":
        import json

        from detections.engine import load_profile, run_file
        try:
            alerts = run_file(a.telemetry, load_profile(a.profile),
                              a.rules.split(",") if a.rules else None)
        except (ValueError, OSError) as e:
            print(f"error: {e}", file=sys.stderr)
            return 1
        for al in alerts:
            print(json.dumps(al, separators=(",", ":")))
        print(f"{len(alerts)} alert(s)", file=sys.stderr)
        return 0

    if a.cmd == "validate-graph":
        try:
            issues = validate(*read_geojson(a.geojson))
        except GraphError as e:
            print(f"error: {e}", file=sys.stderr)
            return 1
        for i in issues:
            print(f"{i.level}: {i.message}")
        errors = sum(i.level == "error" for i in issues)
        print(f"{a.geojson}: {errors} error(s), {len(issues) - errors} warning(s)", file=sys.stderr)
        return 1 if errors else 0

    if a.cmd == "new-site":
        import json

        from .newsite import starter
        out = Path(a.out)
        if out.exists() and not a.force:
            print(f"error: {out} exists (use --force to overwrite)", file=sys.stderr)
            return 1
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(starter(a.lat, a.lon), indent=1) + "\n")
        print(f"wrote {out}; run: python -m haulsim live <scenario.yaml> --site {out}")
        return 0

    if a.cmd == "live":
        from .config import load_scenario
        from .graph import load_graph
        from .live import serve
        sc = load_scenario(a.scenario)
        sc = sc.model_copy(update={"speed": a.speed, "duration_s": 1e9,
                                   
                                   **({"seed": a.seed} if a.seed is not None else {}),
                                   **({"site": str(Path(a.site).resolve())} if a.site else {})})
        try:
            bridge = _bridge(a, sc.speed)
            serve(sc, load_graph(sc.site_path()), a.port, hours=a.hours, bridge=bridge)
        except (ValueError, OSError) as e:
            print(f"error: {e}", file=sys.stderr)
            return 1
        return 0

    from .config import load_scenario
    from .sim import run_scenario
    bridge = None
    try:
        bridge = _bridge(a, a.speed if a.speed is not None else load_scenario(a.scenario).speed)
        if bridge:
            bridge.start()
            if a.modbus:
                print(f"Modbus TCP on {bridge.host}:{bridge.port}", file=sys.stderr)
        run_scenario(a.scenario, a.out, stdout=not a.quiet, speed=a.speed, seed=a.seed,
                     duration_s=a.duration, bridge=bridge)
    except (GraphError, ValueError, OSError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    finally:
        if bridge:
            bridge.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
