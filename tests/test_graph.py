import pytest

from haulsim.graph import GraphError, RoadGraph, read_geojson, validate
from haulsim.models import Edge, Node

from .conftest import SITE


def N(i, t="junction", lat=-29.0, lon=122.0):
    return Node(id=i, type=t, lat=lat, lon=lon)


def E(i, a, b, **kw):
    return Edge(**{"id": i, "from": a, "to": b, "length_m": 100, "speed_limit_kmh": 30, **kw})


BASE = [N("W", "workshop"), N("C", "crusher"), N("D", "dump"), N("F", "pit_face")]


def msgs(nodes, edges):
    return [i.message for i in validate(nodes, edges, {}) if i.level == "error"]


def test_site_file_is_clean():
    assert not [i for i in validate(*read_geojson(SITE)) if i.level == "error"]


def test_duplicates_dangling_unreachable():
    edges = [E("e1", "W", "C"), E("e1", "W", "D"), E("e3", "W", "NOPE")]
    m = " | ".join(msgs([*BASE, N("W", "junction")], edges))
    assert "duplicate node id W" in m
    assert "duplicate edge id e1" in m
    assert "dangling edge e3" in m
    assert "unreachable node F" in m


def test_one_way_makes_unreachable():
    edges = [E("e1", "W", "C"), E("e2", "C", "D"), E("e3", "D", "F", one_way=True)]
    assert any("unreachable node F" in m for m in msgs(BASE, edges))
    assert not any("unreachable node" in m for m in msgs(
        BASE, [E("e1", "W", "C"), E("e2", "C", "D"), E("e3", "D", "F")]))


def test_invalid_graph_refused():
    with pytest.raises(GraphError):
        RoadGraph(BASE, [E("e1", "W", "C")], {})


def test_pathfinding_and_blocked_edges():
    nodes = [*BASE, N("J")]
    edges = [E("e1", "W", "J"), E("e2", "J", "C"), E("e3", "W", "C", length_m=500),
             E("e4", "C", "D"), E("e5", "D", "F")]
    g = RoadGraph(nodes, edges, {})
    assert g.route("W", "C") == ["W", "J", "C"]
    assert g.route("W", "C", blocked={"e2"}) == ["W", "C"]
    assert g.route("W", "D", blocked={"e4"}) is None
