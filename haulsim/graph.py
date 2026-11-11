"""Road graph: GeoJSON loader, validator, geometry helpers and pathfinding."""

from __future__ import annotations

import itertools
import json
import math
from collections import Counter
from pathlib import Path
from typing import NamedTuple

import networkx as nx
from pydantic import ValidationError

from .models import Edge, Node, NodeType

EARTH_R = 6371008.8
LatLon = tuple[float, float]


def haversine_m(a: LatLon, b: LatLon) -> float:
    la1, lo1, la2, lo2 = map(math.radians, (*a, *b))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * EARTH_R * math.asin(math.sqrt(h))


def bearing_deg(a: LatLon, b: LatLon) -> float:
    la1, lo1, la2, lo2 = map(math.radians, (*a, *b))
    y = math.sin(lo2 - lo1) * math.cos(la2)
    x = math.cos(la1) * math.sin(la2) - math.sin(la1) * math.cos(la2) * math.cos(lo2 - lo1)
    return math.degrees(math.atan2(y, x)) % 360


def point_in_polygon(pt: LatLon, poly: list[LatLon]) -> bool:
    """Ray casting; fine at site scale where lat/lon behave like a plane."""
    y, x = pt
    inside = False
    for (y1, x1), (y2, x2) in zip(poly, poly[1:] + poly[:1], strict=True):
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            inside = not inside
    return inside


class GraphError(Exception):
    pass


class Issue(NamedTuple):
    level: str  # "error" | "warning"
    message: str


Geoms = dict[str, list[LatLon]]


def read_geojson(path: str | Path) -> tuple[list[Node], list[Edge], Geoms]:
    try:
        return parse_geojson(json.loads(Path(path).read_text()))
    except (OSError, ValueError) as e:
        raise GraphError(f"cannot read {path}: {e}") from e


def refit_lengths(data: dict) -> dict:
    """Snap edge end vertices to their nodes and set length_m from the drawn geometry (in place)."""
    pts = {f["properties"].get("id"): f["geometry"]["coordinates"] for f in data["features"]
           if f["geometry"]["type"] == "Point"}
    for f in data["features"]:
        if f["geometry"]["type"] != "LineString":
            continue
        c, p = f["geometry"]["coordinates"], f["properties"]
        if p.get("from") in pts:
            c[0] = list(pts[p["from"]])
        if p.get("to") in pts:
            c[-1] = list(pts[p["to"]])
        p["length_m"] = max(1, round(sum(haversine_m((a[1], a[0]), (b[1], b[0]))
                                         for a, b in itertools.pairwise(c))))
    return data


def parse_geojson(data: dict) -> tuple[list[Node], list[Edge], Geoms]:
    """Parse Point (node) and LineString (edge) features; other geometries are map context."""
    nodes: list[Node] = []
    edges: list[Edge] = []
    geoms: Geoms = {}
    try:
        features = data["features"]
    except (KeyError, TypeError) as e:
        raise GraphError(f"not a FeatureCollection: {e}") from e
    for i, f in enumerate(features):
        g, props = f.get("geometry") or {}, f.get("properties") or {}
        try:
            if g.get("type") == "Point":
                lon, lat = g["coordinates"][:2]
                nodes.append(Node(lat=lat, lon=lon, **props))
            elif g.get("type") == "LineString":
                e = Edge(**props)
                edges.append(e)
                geoms.setdefault(e.id, [(lat, lon) for lon, lat in (c[:2] for c in g["coordinates"])])
        except (ValidationError, TypeError, KeyError) as err:
            raise GraphError(f"feature #{i} ({props.get('id', '?')}): {err}") from err
    return nodes, edges, geoms


def _digraph(nodes: list[Node], edges: list[Edge]) -> nx.DiGraph:
    g = nx.DiGraph()
    ids = {n.id for n in nodes}
    g.add_nodes_from(ids)
    for e in edges:
        if e.from_ in ids and e.to in ids:
            g.add_edge(e.from_, e.to, edge=e.id, forward=True, length_m=e.length_m)
            if not e.one_way:
                g.add_edge(e.to, e.from_, edge=e.id, forward=False, length_m=e.length_m)
    return g


def validate(nodes: list[Node], edges: list[Edge], geoms: Geoms) -> list[Issue]:
    out: list[Issue] = []
    err = lambda m: out.append(Issue("error", m))
    warn = lambda m: out.append(Issue("warning", m))

    for kind, items in (("node", nodes), ("edge", edges)):
        for i, n in Counter(x.id for x in items).items():
            if n > 1:
                err(f"duplicate {kind} id {i} ({n} times)")
    ids = {n.id for n in nodes}
    pairs: Counter = Counter()
    for e in edges:
        for end in (e.from_, e.to):
            if end not in ids:
                err(f"dangling edge {e.id}: unknown node {end}")
        if e.from_ == e.to:
            err(f"edge {e.id} is a self-loop")
        pairs[(e.from_, e.to)] += 1
        geom = geoms.get(e.id, [])
        if len(geom) >= 2:
            glen = sum(haversine_m(a, b) for a, b in itertools.pairwise(geom))
            if abs(glen - e.length_m) > 0.15 * e.length_m:
                warn(f"edge {e.id}: length_m {e.length_m} differs from geometry ({glen:.0f} m)")
    for pair, n in pairs.items():
        if n > 1:
            err(f"parallel edges between {pair[0]} and {pair[1]} (graph is not a multigraph)")

    by_type = {t: [n for n in nodes if n.type is t] for t in NodeType}
    for t in (NodeType.workshop, NodeType.crusher, NodeType.dump, NodeType.pit_face):
        if not by_type[t]:
            err(f"no {t.value} node in graph")
    for f in by_type[NodeType.pit_face]:
        if f.material is None:
            warn(f"pit_face {f.id} has no material; defaulting to ore")

    if by_type[NodeType.workshop]:
        hub = by_type[NodeType.workshop][0].id
        g = _digraph(nodes, edges)
        scc = next(c for c in nx.strongly_connected_components(g) if hub in c)
        for n in nodes:  # towers are radio sites, not on the road network
            if n.type is not NodeType.tower and n.id not in scc:
                err(f"unreachable node {n.id}: no route to and from workshop {hub}")
    return out


class RoadGraph:
    def __init__(self, nodes: list[Node], edges: list[Edge], geoms: Geoms):
        errors = [i.message for i in validate(nodes, edges, geoms) if i.level == "error"]
        if errors:
            raise GraphError("; ".join(errors))
        self.nodes = {n.id: n for n in nodes}
        self.edges = {e.id: e for e in edges}
        self.geoms = {}
        self._cum: dict[str, list[float]] = {}
        for e in edges:
            g = geoms.get(e.id) or [self._ll(e.from_), self._ll(e.to)]
            self.geoms[e.id] = g
            cum = [0.0]
            for a, b in itertools.pairwise(g):
                cum.append(cum[-1] + haversine_m(a, b))
            self._cum[e.id] = cum
        self.g = _digraph(nodes, edges)

    def _ll(self, node_id: str) -> LatLon:
        n = self.nodes[node_id]
        return (n.lat, n.lon)

    latlon = _ll

    def edge_between(self, u: str, v: str) -> tuple[Edge, bool]:
        d = self.g[u][v]
        return self.edges[d["edge"]], d["forward"]

    def position(self, edge_id: str, s: float, forward: bool) -> tuple[float, float, float]:
        """(lat, lon, heading_deg) at s metres travelled along the edge in the given direction."""
        e, geom, cum = self.edges[edge_id], self.geoms[edge_id], self._cum[edge_id]
        frac = min(max(s / e.length_m, 0.0), 1.0)
        d = (frac if forward else 1 - frac) * cum[-1]
        k = max(i for i in range(len(cum) - 1) if cum[i] <= d) if len(cum) > 1 else 0
        a, b = geom[k], geom[k + 1]
        t = (d - cum[k]) / (cum[k + 1] - cum[k]) if cum[k + 1] > cum[k] else 0.0
        hdg = bearing_deg(a, b)
        return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t,
                hdg if forward else (hdg + 180) % 360)

    def route(self, src: str, dst: str, blocked: set[str] | None = None) -> list[str] | None:
        """Shortest path by length, skipping edges whose id is in `blocked`; None if no path."""
        blocked = blocked or set()
        view = nx.subgraph_view(self.g, filter_edge=lambda u, v: self.g[u][v]["edge"] not in blocked)
        try:
            return nx.shortest_path(view, src, dst, weight="length_m")
        except (nx.NetworkXNoPath, nx.NodeNotFound):
            return None

    def path_length(self, path: list[str]) -> float:
        return sum(self.g[u][v]["length_m"] for u, v in itertools.pairwise(path))


def load_graph(path: str | Path) -> RoadGraph:
    return RoadGraph(*read_geojson(path))
