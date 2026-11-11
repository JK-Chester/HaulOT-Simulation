"""Generates the fictional "Salt Lake Pit" site: config/fictional_site.png and config/fictional_site.geojson.

Everything is invented and drawn procedurally: the picture is not satellite imagery and not any real site.
The roads in the picture and in the GeoJSON come from the same polylines, so they always line up.
The site sits at latitude 0, longitude 0 (open ocean) so it cannot be mistaken for a real location.

Optional tool dependencies (not project dependencies): pip install pillow numpy
Run: python tools/make_fictional_site.py
"""

import itertools
import json
import math
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

OUT = Path(__file__).resolve().parent.parent / "config"
MPP = 2.0  # metres per image pixel
X0, X1, Y0, Y1 = -2200.0, 3000.0, -1900.0, 1700.0
W, H = int((X1 - X0) / MPP), int((Y1 - Y0) / MPP)
M_DEG = 111_320.0
rng = np.random.default_rng(7)


def px(x: float, y: float) -> tuple[float, float]:
    return (x - X0) / MPP, (Y1 - y) / MPP


def ll(x: float, y: float) -> list[float]:
    return [round(x / M_DEG, 6), round(y / M_DEG, 6)]


# ---------- pit geometry ----------
C, ROT, A, B = (-300.0, 150.0), math.radians(25), 900.0, 580.0


def pert(phi):
    return 1 + 0.07 * np.sin(3 * phi + 1.0) + 0.045 * np.sin(5 * phi + 2.0) + 0.025 * np.sin(8 * phi + 0.5)


def pit_rho(X, Y):
    dx, dy = X - C[0], Y - C[1]
    u, v = dx * math.cos(ROT) + dy * math.sin(ROT), -dx * math.sin(ROT) + dy * math.cos(ROT)
    e1, e2 = u / A, v / B
    phi = np.arctan2(e2, e1)
    return np.hypot(e1, e2) * pert(phi), phi


def pit_point(c: float, phi: float) -> tuple[float, float]:
    rho = c / float(pert(phi))
    u, v = A * rho * math.cos(phi), B * rho * math.sin(phi)
    return (C[0] + u * math.cos(ROT) - v * math.sin(ROT), C[1] + u * math.sin(ROT) + v * math.cos(ROT))


PHI0, TURNS = -0.35, 1.15
RAMP = [pit_point(1.0 - 0.80 * t, PHI0 + 2 * math.pi * TURNS * t) for t in np.linspace(0, 1, 400)]


def chaikin(pts, n=2):
    for _ in range(n):
        out = [pts[0]]
        for p, q in itertools.pairwise(pts):
            out += [(0.75 * p[0] + 0.25 * q[0], 0.75 * p[1] + 0.25 * q[1]),
                    (0.25 * p[0] + 0.75 * q[0], 0.25 * p[1] + 0.75 * q[1])]
        pts = [*out, pts[-1]]
    return pts


def length(pts):
    return sum(math.dist(p, q) for p, q in itertools.pairwise(pts))


# ---------- the network (metres) ----------
R0 = RAMP[0]
RF = RAMP[-1]
ROM = {"x0": 1400, "x1": 1900, "y0": -1150, "y1": -850}  # ROM pad
RING = {"x0": 1350, "x1": 1950, "y0": -1200, "y1": -800}  # ring road around it
NODES = {
    "J-RIM": ("junction", *R0, {}),
    "J-FLOOR": ("junction", *RF, {}),
    "PF-A": ("pit_face", RF[0] - 95, RF[1] + 45, {"material": "ore", "name": "Pit floor face A"}),
    "PF-B": ("pit_face", RF[0] + 70, RF[1] - 75, {"material": "waste", "name": "Pit floor face B"}),
    "DMP-01": ("dump", 1260, 790, {"name": "East waste dump"}),
    "J-ROM": ("junction", RING["x0"], RING["y1"], {}),
    "CRUSHER-01": ("crusher", 1650, RING["y1"], {"name": "Primary crusher bin"}),
    "J-NE": ("junction", RING["x1"], RING["y1"], {}),
    "J-SE": ("junction", RING["x1"], RING["y0"], {}),
    "J-SW": ("junction", RING["x0"], RING["y0"], {}),
    "WS-01": ("workshop", 1720, -1480, {"name": "Workshop"}),
    "GP-01": ("gate_point", 2800, -900, {"name": "Main gate"}),
    "TWR-01": ("tower", RF[0], RF[1], {"name": "Pit floor tower"}),
    "TWR-02": ("tower", 500, 100, {"name": "Pit east tower"}),
    "TWR-03": ("tower", 1000, -300, {"name": "Haul road tower"}),
    "TWR-04": ("tower", 1650, -950, {"name": "Plant tower"}),
    "TWR-05": ("tower", 1000, 550, {"name": "Dump road tower"}),
    "TWR-06": ("tower", 1350, 850, {"name": "Dump tower"}),
}
P = lambda n: NODES[n][1:3]
# a, b, waypoints between them, speed, grade, width_m, node prefix (None = no split), split_m, extra
ROUTES = [
    {"a": "J-FLOOR", "b": "PF-A", "mid": [], "speed": 25, "grade": 0, "width": 18, "prefix": None},
    {"a": "J-FLOOR", "b": "PF-B", "mid": [], "speed": 25, "grade": 0, "width": 18, "prefix": None},
    {"a": "J-FLOOR", "b": "J-RIM", "ramp": True, "speed": 25, "grade": 8, "width": 22, "prefix": "R", "split_m": 230},
    {"a": "J-RIM", "b": "J-ROM", "mid": [(750, 160), (950, -150), (1150, -480), (1250, -700)], "speed": 45, "grade": -2,
         "width": 26, "prefix": "J-", "split_m": 450},
    {"a": "J-RIM", "b": "DMP-01", "mid": [(700, 500), (950, 650)], "speed": 40, "grade": 2, "width": 24, "prefix": "J-", "split_m": 450},
    {"a": "J-ROM", "b": "CRUSHER-01", "mid": [], "speed": 20, "grade": 0, "width": 20, "prefix": None, "gate": "GATE-01"},
    {"a": "CRUSHER-01", "b": "J-NE", "mid": [], "speed": 25, "grade": 0, "width": 20, "prefix": None},
    {"a": "J-ROM", "b": "J-SW", "mid": [], "speed": 25, "grade": 0, "width": 20, "prefix": None},
    {"a": "J-SW", "b": "J-SE", "mid": [], "speed": 25, "grade": 0, "width": 20, "prefix": None},
    {"a": "J-SE", "b": "J-NE", "mid": [], "speed": 25, "grade": 0, "width": 20, "prefix": None},
    {"a": "J-SW", "b": "WS-01", "mid": [(1450, -1360)], "speed": 20, "grade": 0, "width": 18, "prefix": None, "gate": "GATE-02"},
    {"a": "J-NE", "b": "GP-01", "mid": [(2300, -820)], "speed": 30, "grade": 0, "width": 22, "prefix": "J-", "split_m": 600},
]


def route_polyline(r):
    if r.get("ramp"):
        pts = list(reversed(RAMP))  # a = floor, b = rim
        pts[0], pts[-1] = P(r["a"]), P(r["b"])
        return chaikin(pts, 1)
    return chaikin([P(r["a"]), *r["mid"], P(r["b"])], 2)


POLY = [route_polyline(r) for r in ROUTES]


# ---------- image ----------
def noise(cells_x, seed):
    g = np.random.default_rng(seed).random((int(cells_x * H / W) + 2, cells_x + 2)).astype("float32")
    return np.asarray(Image.fromarray((g * 255).astype("uint8")).resize((W, H), Image.BICUBIC), "float32") / 255


def fbm(seed):
    return 0.5 * noise(6, seed) + 0.3 * noise(18, seed + 1) + 0.2 * noise(70, seed + 2)


def render():
    xs = (X0 + (np.arange(W) + 0.5) * MPP).astype("float32")
    ys = (Y1 - (np.arange(H) + 0.5) * MPP).astype("float32")
    X, Y = np.meshgrid(xs, ys)
    n1, n2, n3 = fbm(10), fbm(20), noise(500, 30)  # fine grain: cells smaller than a bench so it doesn't look blocky
    img = np.empty((H, W, 3), "float32")
    sand, rust = np.array([192, 128, 92], "float32"), np.array([168, 96, 66], "float32")
    img[:] = sand + (rust - sand) * n1[..., None]
    img *= (0.94 + 0.12 * n3)[..., None]
    scrub = np.clip((n2 - 0.52) * 6, 0, 1) * np.clip((X + 400) / 1800, 0, 1)  # scrub vegetation, mostly east
    img = img * (1 - 0.7 * scrub[..., None]) + np.array([86, 98, 60], "float32") * 0.7 * scrub[..., None]

    # pit
    rho, phi = pit_rho(X, Y)
    halo = (rho < 1.12) & (rho >= 1.0)
    img[halo] *= np.array([0.78, 0.7, 0.66], "float32")
    inside = rho < 1.0
    s = np.clip((1 - rho) / 0.80, 0, 1)
    nb = 15
    b = s * nb
    k, frac = np.floor(b), b - np.floor(b)
    face = frac < 0.5
    sector = (n2 * 3).astype(int)
    idx = ((k.astype(int) + sector) % 4)
    faces = np.array([(66, 68, 76), (118, 58, 44), (82, 96, 108), (146, 90, 58)], "float32")
    berms = np.array([(198, 163, 128), (206, 172, 132), (186, 152, 122), (202, 166, 122)], "float32")
    col = np.where(face[..., None], faces[idx], berms[idx])
    light = 0.82 + 0.3 * np.cos(phi + ROT - math.radians(135))
    col = col * np.where(face, light, 1.0)[..., None] * (0.92 + 0.16 * n3)[..., None]
    col *= np.where(frac < 0.06, 0.8, 1.0)[..., None]  # crest line
    img[inside] = col[inside]
    floor = rho < 0.2
    img[floor] = (np.array([172, 166, 156], "float32") * (0.9 + 0.2 * n3)[..., None])[floor]
    pond = np.hypot(X - (RF[0] - 150), Y - (RF[1] + 20)) < 55
    img[pond & floor] = (58, 140, 148)

    # waste dump: flat top, banded batters
    dc, drot = (1450.0, 880.0), math.radians(-15)
    dx, dy = X - dc[0], Y - dc[1]
    du, dv = dx * math.cos(drot) + dy * math.sin(drot), -dx * math.sin(drot) + dy * math.cos(drot)
    rd = (np.abs(du / 480) ** 2.4 + np.abs(dv / 300) ** 2.4) ** (1 / 2.4)
    rd = rd * (1 + 0.06 * np.sin(4 * np.arctan2(dv, du) + 1))
    top, batter = rd < 0.78, (rd >= 0.78) & (rd < 1.0)
    img[top] = (np.array([182, 100, 68], "float32") * (0.92 + 0.16 * n3)[..., None])[top]
    stripe = ((rd * 18) % 1) < 0.45
    img[batter] = np.where(stripe[..., None], [120, 66, 50], [170, 110, 80])[batter]

    # ROM pad, tailings storage, plant hardstand
    def rect(x0, x1, y0, y1, colr, jitter=0.1):
        sel = (X >= x0) & (X <= x1) & (Y >= y0) & (Y <= y1)
        img[sel] = (np.array(colr, "float32") * (1 - jitter / 2 + jitter * n3)[..., None])[sel]
        return sel
    rect(1980, 2560, -1280, -760, (150, 150, 146))  # plant hardstand
    rect(ROM["x0"], ROM["x1"], ROM["y0"], ROM["y1"], (208, 190, 158), 0.18)  # ROM pad
    rect(1480, 2000, -1620, -1380, (160, 156, 148))  # workshop yard
    rect(800, 1300, -1560, -1250, (190, 175, 150))  # tailings embankment
    pondm = (X >= 850) & (X <= 1250) & (Y >= -1520) & (Y <= -1290)
    img[pondm] = (52, 138, 142)
    img[(X >= 850) & (X <= 1250) & (Y >= -1330) & (Y <= -1290) & pondm] = (92, 170, 168)

    out = Image.fromarray(np.clip(img, 0, 255).astype("uint8"))
    d = ImageDraw.Draw(out)

    # roads: shoulder then surface, same polylines as the GeoJSON
    for r, pts in zip(ROUTES, POLY, strict=True):
        line = [px(*p) for p in pts]
        w = r["width"] / MPP
        d.line(line, fill=(138, 104, 78), width=int(w + 5), joint="curve")
    for r, pts in zip(ROUTES, POLY, strict=True):
        line = [px(*p) for p in pts]
        d.line(line, fill=(214, 184, 144), width=int(r["width"] / MPP), joint="curve")

    def box(x0, y0, x1, y1, fill, shadow=True):
        lo, hi = sorted((y0, y1))
        a, b = px(x0, hi), px(x1, lo)
        if shadow:
            d.rectangle([a[0] + 3, a[1] + 3, b[0] + 3, b[1] + 3], fill=(70, 62, 56))
        d.rectangle([*a, *b], fill=fill)

    # plant buildings, tanks, crusher, workshop sheds (all invented)
    for i in range(4):
        for j in range(3):
            box(2040 + i * 120, -840 - j * 130, 2040 + i * 120 + 90, -840 - j * 130 - 80, (176 - 8 * j, 176, 182))
    for cx, cy in [(2430, -900), (2430, -1010), (2330, -1180), (2230, -1180)]:
        a = px(cx, cy)
        d.ellipse([a[0] - 14, a[1] - 14, a[0] + 14, a[1] + 14], fill=(222, 222, 226), outline=(120, 120, 124))
    box(1620, RING["y1"] + 6, 1690, RING["y1"] + 46, (74, 74, 80))  # crusher
    box(1624, RING["y1"] + 46, 1686, RING["y1"] + 62, (110, 110, 116))  # feed bin
    for i in range(3):
        box(1520 + i * 140, -1400, 1520 + i * 140 + 110, -1470, (172, 170, 164))  # workshop sheds
    for i in range(2):
        box(1560 + i * 160, -1500, 1560 + i * 160 + 100, -1560, (150, 148, 144))
    gx, gy = px(2800, -900)
    d.rectangle([gx - 6, gy - 22, gx + 6, gy + 22], fill=(90, 90, 96))  # gatehouse

    out = out.filter(ImageFilter.GaussianBlur(0.7))
    arr = np.asarray(out, "float32") + rng.normal(0, 2.2, (H, W, 1)).astype("float32")
    return Image.fromarray(np.clip(arr, 0, 255).astype("uint8"))


# ---------- geojson ----------
def split_idx(pts, split_m):
    cum = [0.0]
    for p, q in itertools.pairwise(pts):
        cum.append(cum[-1] + math.dist(p, q))
    n = max(1, round(cum[-1] / split_m))
    idx = [0]
    for kk in range(1, n):
        t = cum[-1] * kk / n
        i = min(range(1, len(pts) - 1), key=lambda j: abs(cum[j] - t))
        if i > idx[-1]:
            idx.append(i)
    return [*idx, len(pts) - 1]


def thin(pts, step=35.0):
    out, acc = [pts[0]], 0.0
    for p, q in itertools.pairwise(pts):
        acc += math.dist(p, q)
        if acc >= step:
            out.append(q)
            acc = 0.0
    if out[-1] != pts[-1]:
        out.append(pts[-1])
    return out


def build_geojson():
    nodes = dict(NODES)
    counters = {}
    edges = []
    for r, pts in zip(ROUTES, POLY, strict=True):
        pts = thin(pts)
        prefix = r.get("prefix")
        idx = split_idx(pts, r.get("split_m", 1e9)) if prefix else [0, len(pts) - 1]
        ids = [r["a"]]
        for kk in range(1, len(idx) - 1):
            counters[prefix] = counters.get(prefix, 0) + 1
            nid = f"R{counters[prefix]}" if prefix == "R" else f"J-{counters[prefix]:02d}"
            nodes[nid] = ("ramp" if prefix == "R" else "junction", *pts[idx[kk]], {})
            ids.append(nid)
        ids.append(r["b"])
        for kk in range(len(ids) - 1):
            seg = pts[idx[kk]: idx[kk + 1] + 1]
            props = {"from": ids[kk], "to": ids[kk + 1], "speed_limit_kmh": r["speed"],
                     "grade_pct": r["grade"], "one_way": False}
            if r.get("gate"):
                props["gate_id"] = r["gate"]
            edges.append((props, seg))
    feats = []
    x0, x1, y0, y1 = X0, X1, Y0, Y1
    box = [ll(x0, y0), ll(x1, y0), ll(x1, y1), ll(x0, y1), ll(x0, y0)]
    feats.append({"type": "Feature", "properties": {"kind": "basemap_image", "src": "fictional_site.png"},
                  "geometry": {"type": "Polygon", "coordinates": [box]}})
    for nid, (t, x, y, extra) in nodes.items():
        feats.append({"type": "Feature", "properties": {"id": nid, "type": t, **extra},
                      "geometry": {"type": "Point", "coordinates": ll(x, y)}})
    for i, (props, seg) in enumerate(edges, 1):
        feats.append({"type": "Feature",
                      "properties": {"id": f"E{i:02d}", **props, "length_m": max(1, round(length(seg)))},
                      "geometry": {"type": "LineString", "coordinates": [ll(*p) for p in seg]}})
    return {"type": "FeatureCollection", "features": feats}


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    (OUT / "fictional_site.geojson").write_text(json.dumps(build_geojson(), indent=1) + "\n")
    print("wrote fictional_site.geojson")
    if "--no-image" not in sys.argv:
        render().save(OUT / "fictional_site.png", optimize=True)
        print("wrote fictional_site.png", W, "x", H)
