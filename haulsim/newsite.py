"""Starter site generator: a small, valid road network around any lat/lon, to reshape in the viewer."""

from __future__ import annotations

import math

from .graph import refit_lengths

# id: (type, east_m, north_m, extra properties)
NODES = {
    "WS-01": ("workshop", 0, 0, {}),
    "J-01": ("junction", 0, 160, {}),
    "CRUSHER-01": ("crusher", 200, 260, {}),
    "DMP-01": ("dump", -260, 300, {}),
    "J-02": ("junction", -60, 380, {}),
    "PF-A": ("pit_face", -180, 560, {"material": "ore"}),
    "PF-B": ("pit_face", 60, 580, {"material": "waste"}),
    "TWR-01": ("tower", -250, 150, {}),
    "TWR-02": ("tower", 150, 500, {}),
}
# from, to, speed_limit_kmh, grade_pct, extra
EDGES = [
    ("WS-01", "J-01", 15, 0, {"gate_id": "GATE-02"}),
    ("J-01", "CRUSHER-01", 15, 0, {"gate_id": "GATE-01"}),
    ("J-01", "DMP-01", 35, 0, {}),
    ("J-01", "J-02", 30, 3, {}),
    ("J-02", "PF-A", 25, 0, {}),
    ("J-02", "PF-B", 25, 0, {}),
]


def starter(lat: float, lon: float) -> dict:
    m_lat, m_lon = 111_320.0, 111_320.0 * math.cos(math.radians(lat))

    def ll(x: float, y: float) -> list[float]:
        return [round(lon + x / m_lon, 6), round(lat + y / m_lat, 6)]

    feats = [{"type": "Feature", "properties": {"id": i, "type": t, **extra},
              "geometry": {"type": "Point", "coordinates": ll(x, y)}}
             for i, (t, x, y, extra) in NODES.items()]
    for n, (a, b, vmax, grade, extra) in enumerate(EDGES, 1):
        coords = [ll(*NODES[a][1:3]), ll(*NODES[b][1:3])]
        feats.append({"type": "Feature",
                      "properties": {"id": f"E{n:02d}", "from": a, "to": b, "length_m": 1,
                                     "speed_limit_kmh": vmax, "grade_pct": grade,
                                     "one_way": False, **extra},
                      "geometry": {"type": "LineString", "coordinates": coords}})
    return refit_lengths({"type": "FeatureCollection", "features": feats})
