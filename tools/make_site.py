"""Regenerates config/site.geojson from the metre offsets below (east, north of the site centre).

The file is hand-drawn and fictional. Edit this script, or edit the GeoJSON directly in geojson.io
(see tools/draw_graph.md). Edge lengths are computed from the drawn geometry.
"""

import itertools
import json
import math
import sys
from pathlib import Path

LAT0, LON0 = -29.08, 122.42
M_LAT = 111_320.0
M_LON = M_LAT * math.cos(math.radians(LAT0))


def ll(x: float, y: float) -> list[float]:
    return [round(LON0 + x / M_LON, 6), round(LAT0 + y / M_LAT, 6)]


def dist(a, b) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


# id: (type, x, y, extra properties)
# Pit, ramp and rim-road alignments were traced by eye over public satellite imagery (approximate).
NODES = {
    "WS-01": ("workshop", 1550, -1250, {"name": "Workshop"}),
    "J-PLANT": ("junction", 1350, -950, {}),
    "CRUSHER-01": ("crusher", 1450, -1030, {"name": "Primary crusher bin"}),
    "GP-01": ("gate_point", 1850, -1050, {"name": "Main gate"}),
    "J-RIM": ("junction", 900, -420, {}),
    "J-RIMS": ("junction", 718, -203, {}),
    "J-RIMN": ("junction", 735, 100, {}),
    "J-DUMP": ("junction", 1080, 40, {}),
    "DMP-01": ("dump", 1430, 580, {"name": "NE waste dump"}),
    "R11": ("ramp", 547, 31, {}),
    "R10": ("ramp", 497, -2, {}),
    "R9": ("ramp", 367, -107, {}),
    "R8": ("ramp", 207, -219, {}),
    "R7": ("ramp", 72, -207, {}),
    "R6": ("ramp", 132, -87, {}),
    "R5": ("ramp", 110, -40, {}),
    "R4": ("ramp", 120, 40, {}),
    "R3": ("ramp", 150, 133, {}),
    "R2": ("ramp", 95, 160, {}),
    "R1": ("ramp", 10, 165, {}),
    "PF-A": ("pit_face", -250, 95, {"material": "ore", "name": "Pit floor face A"}),
    "PF-B": ("pit_face", -170, 150, {"material": "waste", "name": "Pit floor face B"}),
    "J-FLOOR": ("junction", -90, 142, {}),
    "TWR-01": ("tower", -300, 250, {"name": "Pit west tower"}),
    "TWR-02": ("tower", 950, -200, {"name": "Pit east tower"}),
    "TWR-03": ("tower", 1500, -1000, {"name": "Plant tower"}),
}

SL = {"single_lane": True}
# from, to, speed_limit_kmh, grade_pct, extra, via points
EDGES = [
    ("PF-A", "J-FLOOR", 25, 0, {}, [(-200, 130)]),
    ("PF-B", "J-FLOOR", 25, 0, {}, []),
    ("J-FLOOR", "R1", 25, 4, {}, [(-40, 175)]),
    ("R1", "R2", 20, 8, SL, [(60, 185)]),
    ("R2", "R3", 20, 8, SL, [(130, 165)]),
    ("R3", "R4", 20, 8, SL, [(145, 85)]),
    ("R4", "R5", 20, 8, SL, []),
    ("R5", "R6", 20, 8, SL, []),
    ("R6", "R7", 20, 8, SL, [(100, -150)]),
    ("R7", "R8", 20, 8, SL, [(130, -245)]),
    ("R8", "R9", 20, 8, SL, [(290, -180)]),
    ("R9", "R10", 20, 8, SL, [(430, -50)]),
    ("R10", "R11", 20, 8, SL, []),
    ("R11", "J-RIMN", 40, 3, {}, [(640, 70)]),
    ("J-RIMN", "J-RIMS", 40, 0, {}, [(730, -50)]),
    ("J-RIMS", "J-RIM", 40, 0, {}, [(800, -330)]),
    ("J-RIM", "J-PLANT", 40, 0, {}, [(1100, -600), (1250, -800)]),
    ("J-RIM", "J-DUMP", 40, 2, {}, [(980, -150)]),
    ("J-DUMP", "DMP-01", 35, 0, {}, [(1070, 300), (1100, 520)]),
    ("J-PLANT", "CRUSHER-01", 15, 0, {"gate_id": "GATE-01"}, []),
    ("J-PLANT", "WS-01", 15, 0, {"gate_id": "GATE-02"}, [(1480, -1100)]),
    ("J-PLANT", "GP-01", 30, 0, {}, [(1600, -1000)]),
]


def feature(geom, props):
    return {"type": "Feature", "properties": props, "geometry": geom}


def main(out: Path) -> None:
    feats = []
    ell = [[round(a, 6) for a in ll(-50 + 800 * math.cos(t), 80 + 560 * math.sin(t))]
           for t in (2 * math.pi * i / 36 for i in range(37))]
    feats.append(feature({"type": "Polygon", "coordinates": [ell]}, {"kind": "pit_outline"}))
    lake = [ll(x, y) for x, y in [(-1500, -900), (-1300, -400), (-1450, 300), (-1250, 900),
                                  (-2200, 900), (-2300, -200), (-2000, -900), (-1500, -900)]]
    feats.append(feature({"type": "Polygon", "coordinates": [lake]}, {"kind": "salt_lake"}))
    plant = [ll(x, y) for x, y in [(1250, -850), (1750, -850), (1750, -1350), (1250, -1350),
                                   (1250, -850)]]
    feats.append(feature({"type": "Polygon", "coordinates": [plant]}, {"kind": "plant_area"}))
    for nid, (typ, x, y, extra) in NODES.items():
        feats.append(feature({"type": "Point", "coordinates": ll(x, y)},
                             {"id": nid, "type": typ, **extra}))
    for i, (a, b, vmax, grade, extra, via) in enumerate(EDGES, 1):
        pts = [NODES[a][1:3], *via, NODES[b][1:3]]
        length = sum(dist(p, q) for p, q in itertools.pairwise(pts))
        props = {"id": f"E{i:02d}", "from": a, "to": b, "length_m": round(length),
                 "speed_limit_kmh": vmax, "grade_pct": grade, "one_way": False, **extra}
        feats.append(feature({"type": "LineString", "coordinates": [ll(*p) for p in pts]}, props))
    out.write_text(json.dumps({"type": "FeatureCollection", "features": feats}, indent=1) + "\n")


if __name__ == "__main__":
    main(Path(sys.argv[1] if len(sys.argv) > 1 else "config/site.geojson"))
