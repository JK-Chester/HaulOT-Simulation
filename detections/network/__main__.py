"""python -m detections.network learn <baseline.pcap>... -o allowlist.json | check <capture.pcap> --allowlist allowlist.json"""

from __future__ import annotations

import argparse
import json
import sys

from . import modbus_net


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="detections.network", description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    le = sub.add_parser("learn", help="build an allowlist from a baseline capture of legitimate traffic")
    le.add_argument("pcaps", nargs="+")
    le.add_argument("-o", "--out", default="out/modbus_allowlist.json")
    le.add_argument("--port", type=int, default=5020)
    ch = sub.add_parser("check", help="print alerts for traffic outside the allowlist (JSON Lines)")
    ch.add_argument("pcap")
    ch.add_argument("--allowlist", default="out/modbus_allowlist.json")
    ch.add_argument("--port", type=int, help="server port (default: the one in the allowlist)")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "learn":
            allow = modbus_net.learn(a.pcaps, a.port)
            modbus_net.save(allow, a.out)
            print(f"{len(allow['clients'])} client(s), {len(allow['functions'])} function code(s), "
                  f"{len(allow['tuples'])} request pattern(s) -> {a.out}", file=sys.stderr)
            return 0
        alerts = modbus_net.check(a.pcap, modbus_net.load(a.allowlist), a.port)
    except (ValueError, OSError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    for al in alerts:
        print(json.dumps(al, separators=(",", ":")))
    print(f"{len(alerts)} alert(s)", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
