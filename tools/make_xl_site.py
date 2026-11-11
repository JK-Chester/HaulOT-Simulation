"""Build a busier, more realistic mine from the fictional site.

Pit: an irregular outline (lobes and embayments) with ONE continuous ramp that follows the wall like a real haul
road: long runs along the benches, tight bends where the wall turns, and two hairpin switchbacks where the road
doubles back across a face. The ramp's grade is set from the pit depth, so it always reaches the rim at the
chosen depth. The loading floor has a floor road, two branch junctions and four faces.
Everywhere else roads are straight or take one gentle bend, not wiggles.
Extra operations: a second waste dump behind a gate, fuel/wash bay, explosives magazine road, towers, and facility
areas as map-context polygons.

Writes config/site_xl.geojson. Usage: python tools/make_xl_site.py. Everything here is invented."""
import itertools
import json
import math
from pathlib import Path

from haulsim.graph import RoadGraph, parse_geojson, refit_lengths

root = Path(__file__).resolve().parent.parent
d = json.loads((root / "config/fictional_site.geojson").read_text())
feats = d["features"]
P = {f["properties"]["id"]: f for f in feats if f["geometry"]["type"] == "Point"}
pts = [f["geometry"]["coordinates"] for f in P.values()]
lon0 = sum(p[0] for p in pts) / len(pts)
lat0 = sum(p[1] for p in pts) / len(pts)
mx = 111320 * math.cos(math.radians(lat0))
ll = lambda x, y: [round(lon0 + x / mx, 7), round(lat0 + y / 111320, 7)]
xy = lambda c: ((c[0] - lon0) * mx, (c[1] - lat0) * 111320)

DEPTH, R0, TURNS, R_START, N_RAMP = 420.0, 1150.0, 1.25, 430.0, 14
FS = 1.2                                    # spread of the loading floor
fl = xy(P["J-FLOOR"]["geometry"]["coordinates"])
Rout = lambda th: R0 * (1 + .16 * math.sin(2 * th + 1.1) + .11 * math.sin(3 * th + .4) + .06 * math.sin(5 * th + 2.0))
TH_END = 0.0                                # the ramp leaves the pit towards the east, where the plant and dumps are

OBST = []                                   # corners of facility areas: the pit outline must keep clear of these

# ---- 2. outer network moves rigidly so the ramp's end meets the old J-RIM junction ----
old_rim = xy(P["J-RIM"]["geometry"]["coordinates"])
new_rim = (fl[0] + Rout(TH_END) + 150, fl[1])
dx, dy = new_rim[0] - old_rim[0], new_rim[1] - old_rim[1]
old_pit = {f"R{i}" for i in range(1, 15)} | {"PF-A", "PF-B"}
drop_edges = {f"E{i:02d}" for i in range(1, 18)}
feats[:] = [f for f in feats if f["properties"].get("id") not in old_pit | drop_edges]
for f in feats:
    g, p = f["geometry"], f["properties"]
    if g["type"] == "Point" and p["id"] not in ("J-FLOOR", "TWR-01"):
        c = xy(g["coordinates"]); g["coordinates"] = ll(c[0] + dx, c[1] + dy)
    elif g["type"] == "LineString":
        g["coordinates"] = [ll(xy(c)[0] + dx, xy(c)[1] + dy) for c in g["coordinates"]]

def node(i, t, x, y, **p):
    feats.append({"type": "Feature", "properties": {"id": i, "type": t, **p}, "geometry": {"type": "Point", "coordinates": ll(x, y)}})

def road(i, a, b, via, grade=0, kmh=40, **p):
    pos = {f["properties"]["id"]: f["geometry"]["coordinates"] for f in feats if f["geometry"]["type"] == "Point"}
    feats.append({"type": "Feature", "properties": {"id": i, "from": a, "to": b, "length_m": 1, "speed_limit_kmh": kmh, "grade_pct": grade, "one_way": False, **p},
                  "geometry": {"type": "LineString", "coordinates": [pos[a], *[ll(*v) for v in via], pos[b]]}})

def area(kind, name, x0, y0, x1, y1):
    OBST.extend([(x0, y0), (x1, y0), (x1, y1), (x0, y1)])
    feats.append({"type": "Feature", "properties": {"kind": kind, "name": name},
                  "geometry": {"type": "Polygon", "coordinates": [[ll(x0, y0), ll(x1, y0), ll(x1, y1), ll(x0, y1), ll(x0, y0)]]}})

F = lambda x, y: (fl[0] + x * FS, fl[1] + y * FS)    # metres from the pit-floor junction
A = lambda x, y: (x + dx, y + dy)                    # original-frame coordinates, moved with the pit exit

# ---- 3. floor: road, two junctions, four faces ----
node("J-FA", "junction", *F(-110, 30)); node("J-FB", "junction", *F(115, 55))
node("PF-A", "pit_face", *F(-215, 75), material="ore", name="Pit floor face A")
node("PF-C", "pit_face", *F(-195, -100), material="ore", name="Pit floor face C")
node("PF-B", "pit_face", *F(210, 110), material="waste", name="Pit floor face B")
node("PF-D", "pit_face", *F(120, 205), material="waste", name="Pit floor face D")
road("E01", "J-FLOOR", "J-FA", [F(-55, 10)], 0, 25); road("E02", "J-FLOOR", "J-FB", [F(55, 28)], 0, 25)
road("E30", "J-FA", "PF-A", [F(-165, 58)], 0, 25); road("E31", "J-FA", "PF-C", [F(-160, -35)], 0, 25)
road("E36", "J-FB", "PF-B", [F(170, 85)], 0, 25); road("E37", "J-FB", "PF-D", [F(118, 130)], 0, 25)

# ---- 4. more operations ----
node("J-07", "junction", *A(70, 640))
node("DMP-02", "dump", *A(-200, 960), name="North waste dump")
road("E32", "J-RIM", "J-07", [A(40, 480)], 2, 45, gate_id="GATE-03")   # nearer than DMP-01 until GATE-03 fails
road("E33", "J-07", "DMP-02", [A(-50, 770), A(-120, 880)], 2, 40)
node("TWR-07", "tower", *A(-200, 880), name="North dump tower")
node("WS-02", "workshop", *A(640, -1520), name="Fuel and wash bay")
road("E34", "J-SW", "WS-02", [A(780, -1350)], 0, 20)
node("TWR-08", "tower", *A(760, -1380), name="South plant tower")
node("J-MAG", "junction", *A(-1100, 1250), name="Explosives magazine")
road("E35", "DMP-02", "J-MAG", [A(-500, 1070), A(-800, 1190)], 0, 30, single_lane=True)
for kind, name, x0, y0, x1, y1 in [
        ("processing_plant", "Processing plant", 1480, -1140, 1960, -980), ("tailings", "Tailings storage", 1750, -1650, 2450, -1250),
        ("solar", "Solar farm", 80, -900, 540, -620), ("admin", "Admin and gatehouse", 2050, -1040, 2250, -930),
        ("laydown", "Laydown yard", 330, -1500, 590, -1340), ("magazine", "Explosives magazine", -1180, 1190, -1030, 1310)]:
    a, b = A(x0, y0), A(x1, y1); area(kind, name, a[0], a[1], b[0], b[1])

# ---- 5. plant loop corners chamfered; roads straight except for one gentle bend where they are long ----
pos = lambda i: next(f["geometry"]["coordinates"] for f in feats if f["geometry"]["type"] == "Point" and f["properties"]["id"] == i)
edge = lambda e: next(f for f in feats if f["geometry"]["type"] == "LineString" and f["properties"]["id"] == e)
for i, (ax, ay) in (("J-SW", (140, 140)), ("J-SE", (-140, 140)), ("J-NE", (-140, -140))):
    c = xy(P[i]["geometry"]["coordinates"]); P[i]["geometry"]["coordinates"] = ll(c[0] + ax, c[1] + ay)
for e in ("E24", "E25", "E26", "E27", "E28", "E29"):
    f = edge(e); f["geometry"]["coordinates"] = [pos(f["properties"]["from"]), pos(f["properties"]["to"])]

def bend(eid, bulge):
    """One smooth half-sine bulge sideways (metres): a sweeping curve, not a wiggle."""
    f = edge(eid); c = [xy(p) for p in f["geometry"]["coordinates"]]
    L = [0.0]
    for a, b in itertools.pairwise(c):
        L.append(L[-1] + math.dist(a, b))
    tot = L[-1]; n = max(4, int(tot / 60)); out = []
    for k in range(n + 1):
        s = tot * k / n; i = max(j for j in range(len(L) - 1) if L[j] <= s); t = (s - L[i]) / (L[i + 1] - L[i] or 1)
        px = c[i][0] + t * (c[i + 1][0] - c[i][0]); py = c[i][1] + t * (c[i + 1][1] - c[i][1])
        ddx, ddy = c[i + 1][0] - c[i][0], c[i + 1][1] - c[i][1]; l = math.hypot(ddx, ddy) or 1
        o = bulge * math.sin(math.pi * s / tot)
        out.append((px - ddy / l * o, py + ddx / l * o))
    f["geometry"]["coordinates"] = [ll(*p) for p in out]

for e, b in (("E18", 90), ("E19", -80), ("E20", 60), ("E21", 70), ("E22", -50), ("E29", 90), ("E32", 50), ("E33", -40), ("E35", 90)):
    bend(e, b)

# ---- keep the pit outline clear of every road, node and facility outside the pit ----
FLOORIDS = {"J-FLOOR", "J-FA", "J-FB", "PF-A", "PF-B", "PF-C", "PF-D", "TWR-01", "E01", "E02", "E30", "E31", "E36", "E37"}
obst = list(OBST)
for f in feats:
    g, p = f["geometry"], f["properties"]
    if p.get("id") in FLOORIDS:
        continue
    if g["type"] == "Point":
        obst.append(xy(g["coordinates"]))
    elif g["type"] == "LineString":
        obst += [xy(c) for c in g["coordinates"]]
obst = [o for o in obst if math.dist(o, new_rim) > 450 and math.dist(o, fl) < 5000]
KB = 360
cap = [1e9] * KB
for ox, oy in obst:
    r = math.hypot(ox - fl[0], oy - fl[1]); th = math.atan2(oy - fl[1], ox - fl[0]); w = min(.5, 280 / r)
    for k in range(KB):
        if abs((2 * math.pi * k / KB - th + math.pi) % (2 * math.pi) - math.pi) <= w:
            cap[k] = min(cap[k], r - 230)
smooth = lambda a, n: [sum(a[(k + j) % KB] for j in range(-n, n + 1)) / (2 * n + 1) for k in range(KB)]
Rk = [min(Rout(2 * math.pi * k / KB), cap[k]) for k in range(KB)]
Rk = smooth(smooth(Rk, 6), 6)
Rk = smooth([min(Rk[k], cap[k]) for k in range(KB)], 2)
def Rf(th):
    u = (th % (2 * math.pi)) / (2 * math.pi) * KB; k = int(u) % KB
    return Rk[k] + (Rk[(k + 1) % KB] - Rk[k]) * (u - int(u))
print(f"pit outline radius {min(Rk):.0f}-{max(Rk):.0f} m (was {R0 * 0.73:.0f}-{R0 * 1.34:.0f})")

# ---- 1. the ramp: a spiral whose radius follows the outline, with two switchback windows ----
WINDOWS = [(.28, .48, 1.5, .50), (.64, .78, 1.0, .48)]       # (p start, p end, oscillations, swing in radians)
env = lambda p: sum(math.sin(math.pi * (p - a) / (b - a)) ** 2 for a, b, n, A in WINDOWS if a <= p <= b)
zig = lambda p: sum(A * math.sin(2 * math.pi * n * (p - a) / (b - a)) * math.sin(math.pi * (p - a) / (b - a)) ** 2 for a, b, n, A in WINDOWS if a <= p <= b)
th_lin = lambda p: TH_END + TURNS * 2 * math.pi * (1 - p)
N = 9000
ps = [i / N for i in range(N + 1)]
cw, acc = [], 0.0
for p in ps:
    acc += 1 + 2.5 * env(p); cw.append(acc)                  # the wall is steeper in the switchback windows: faster radial gain
curve = []
for p, c in zip(ps, cw):
    th = th_lin(p) + zig(p); r = R_START + (Rf(th_lin(p)) - 70 - R_START) * c / cw[-1]
    curve.append((fl[0] + r * math.cos(th), fl[1] + r * math.sin(th)))
# resample to 20 m and ease only the tight spots until every bend has a radius of at least MIN_R (road half-width plus bench room)
MIN_R = 95.0
def resample(c, step):
    cum = [0.0]
    for a, b in itertools.pairwise(c):
        cum.append(cum[-1] + math.dist(a, b))
    out, j = [], 0
    for k in range(int(cum[-1] / step) + 1):
        s_ = k * step
        while cum[j + 1] < s_:
            j += 1
        t = (s_ - cum[j]) / ((cum[j + 1] - cum[j]) or 1)
        out.append((c[j][0] + t * (c[j + 1][0] - c[j][0]), c[j][1] + t * (c[j + 1][1] - c[j][1])))
    out[-1] = c[-1]
    return out
def radii(c, k=2):
    r = [1e9] * len(c)
    for i in range(k, len(c) - k):
        a, b, e = c[i - k], c[i], c[i + k]
        area = abs((b[0] - a[0]) * (e[1] - a[1]) - (b[1] - a[1]) * (e[0] - a[0])) / 2
        if area > 1e-6:
            r[i] = math.dist(a, b) * math.dist(b, e) * math.dist(a, e) / (4 * area)
    return r
curve = resample(curve, 20.0)
it = 0
while it < 4000:
    rr = radii(curve)
    if min(rr) >= MIN_R:
        break
    tight = {j for i, v in enumerate(rr) if v < MIN_R * 1.15 for j in range(max(1, i - 6), min(len(curve) - 1, i + 7))}
    curve = [(((curve[i - 1][0] + 2 * curve[i][0] + curve[i + 1][0]) / 4, (curve[i - 1][1] + 2 * curve[i][1] + curve[i + 1][1]) / 4) if i in tight else curve[i]) if 0 < i < len(curve) - 1 else curve[i] for i in range(len(curve))]
    it += 1
min_r = min(radii(curve))
sacc = [0.0]
for a, b in itertools.pairwise(curve):
    sacc.append(sacc[-1] + math.dist(a, b))
Ltot = sacc[-1]
node_idx = [min(range(len(sacc)), key=lambda i: abs(sacc[i] - Ltot * k / (N_RAMP - 1))) for k in range(N_RAMP)]
ramp_pos = [curve[i] for i in node_idx]

for k, (x, y) in enumerate(ramp_pos):
    node(f"R{k + 1}", "ramp", x, y)
ramp_len = sum(math.dist(a, b) for a, b in itertools.pairwise(ramp_pos)) + math.dist(ramp_pos[-1], new_rim)
grade = round(100 * DEPTH / (Ltot + math.dist(ramp_pos[-1], new_rim)), 2)
road("E03", "J-FLOOR", "R1", [], 0, 25)                                              # floor to the foot of the ramp
for k in range(N_RAMP - 1):
    i0, i1 = node_idx[k], node_idx[k + 1]; step = 2
    road(f"E{k + 4:02d}", f"R{k + 1}", f"R{k + 2}", [curve[i] for i in range(i0 + step, i1 - step // 2, step)], grade, 25)
road("E17", f"R{N_RAMP}", "J-RIM", [], grade, 25)
# pit outline polygon (rim), used for the terrain's rim and bench mask
ring = [ll(fl[0] + (Rf(2 * math.pi * k / 90) + 35) * math.cos(2 * math.pi * k / 90), fl[1] + (Rf(2 * math.pi * k / 90) + 35) * math.sin(2 * math.pi * k / 90)) for k in range(91)]
feats.append({"type": "Feature", "properties": {"kind": "pit_outline"}, "geometry": {"type": "Polygon", "coordinates": [ring]}})

# ---- 6. towers: wherever a ramp node is more than 650 m from every tower ----
ramps = [f"R{i}" for i in range(1, N_RAMP + 1)]
towers = lambda: [xy(f["geometry"]["coordinates"]) for f in feats if f["geometry"]["type"] == "Point" and f["properties"]["type"] == "tower"]
n_t = 8
while True:
    node_pos = {f["properties"]["id"]: xy(f["geometry"]["coordinates"]) for f in feats if f["geometry"]["type"] == "Point"}
    far = max((min(math.dist(node_pos[r], t) for t in towers()), r) for r in ramps)
    if far[0] <= 650:
        break
    n_t += 1
    c = node_pos[far[1]]
    node(f"TWR-{n_t:02d}", "tower", c[0] + 25, c[1] + 25, name=f"Pit wall tower {n_t - 8}")

refit_lengths(d)
RoadGraph(*parse_geojson(d))  # validates
(root / "config/site_xl.geojson").write_text(json.dumps(d, indent=1) + "\n")
print(f"wrote config/site_xl.geojson: {len(feats)} features, {n_t} towers, ramp {Ltot + math.dist(ramp_pos[-1], new_rim):.0f} m at {grade}%, tightest bend radius {min_r:.0f} m ({it} easing passes)")
