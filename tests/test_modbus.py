"""Modbus bridge: reads show the devices, writes reach handle_command at the next tick, and determinism holds."""
import socket
import struct

import pytest

from haulsim.__main__ import main
from haulsim.clock import SimClock
from haulsim.config import load_scenario
from haulsim.graph import load_graph
from haulsim.output.base import OutputAdapter
from haulsim.output.jsonl import JsonlAdapter
from haulsim.output.modbus import FieldbusBridge
from haulsim.sim import Simulation, run_scenario
from tests.conftest import FIX, SITE
from tests.test_golden import GOLDEN_SHA256, _digest

pymodbus = pytest.importorskip("pymodbus")
from pymodbus.client import ModbusTcpClient


class ListAdapter(OutputAdapter):
    def __init__(self):
        self.events = []

    def emit(self, event):
        self.events.append(event)


def make(adapter, bridge, scenario="scenario_baseline.yaml"):
    sc = load_scenario(FIX / scenario).model_copy(update={"site": str(SITE)})
    return Simulation(sc, load_graph(SITE), adapter, SimClock(sc.tick_s, 0, sc.start_time), bridge=bridge)


def tick(sim, n=1):
    for _ in range(n):
        sim.step()
        sim.clock.advance()


@pytest.fixture
def rig():
    bridge, adapter = FieldbusBridge(port=0), ListAdapter()
    sim = make(adapter, bridge)
    bridge.start()
    client = ModbusTcpClient("127.0.0.1", port=bridge.port, timeout=3, retries=0)
    assert client.connect()
    yield sim, adapter, bridge, client
    client.close()
    bridge.close()


def writes(adapter):
    return [e for e in adapter.events if e.type == "modbus_write"]


def test_server_starts_and_stops_cleanly():
    bridge = FieldbusBridge(port=0)
    make(ListAdapter(), bridge)
    bridge.start()
    port = bridge.port
    socket.create_connection(("127.0.0.1", port), timeout=2).close()
    bridge.close()
    with pytest.raises(OSError):
        socket.create_connection(("127.0.0.1", port), timeout=1)


def test_unit_ids_follow_the_device_ids(rig):
    _, _, bridge, _ = rig
    assert sorted(bridge.units) == [1, 2, 101, 201, 202, 203]  # GATE-01/02, CRUSHER-01, TWR-01/02/03


def test_reads_return_the_snapshot_with_the_register_map_scaling(rig):
    sim, _, _, c = rig
    tick(sim, 30)
    snap = sim.towers["TWR-01"].snapshot()
    regs = c.read_input_registers(0, count=6, device_id=201).registers
    assert regs == [2, round(snap["latency_ms"] * 10), round(snap["packet_loss_pct"] * 100),
                    round(snap["cpu_pct"] * 10), round(snap["mem_pct"] * 10), snap["connected_trucks"]]
    assert c.read_holding_registers(0, count=6, device_id=201).registers == regs  # FC3 mirrors FC4
    assert c.read_coils(0, count=1, device_id=1).bits[0] is False
    assert c.read_discrete_inputs(0, count=2, device_id=101).bits[:2] == [False, True]  # no alarm, dump permitted


def test_a_gate_write_is_applied_at_the_next_tick_and_logged(rig):
    sim, adapter, _, c = rig
    tick(sim, 2)
    assert not c.write_coil(0, True, device_id=1).isError()
    assert not sim.gates["GATE-01"].cmd_open  # queued, not applied: the network never touches the devices
    tick(sim)
    assert sim.gates["GATE-01"].cmd_open
    (ev,) = writes(adapter)
    assert ev.source == "GATE-01"
    assert {k: ev.data[k] for k in ("unit", "function", "address", "value", "result")} == \
        {"unit": 1, "function": 5, "address": 0, "value": 1, "result": "applied"}
    assert ev.data["client"].startswith("127.0.0.1:")


def test_crusher_write_and_multiple_coil_write(rig):
    sim, adapter, _, c = rig
    c.write_coils(0, [False], device_id=101)  # function 15
    tick(sim)
    assert not sim.crushers["CRUSHER-01"].running
    assert writes(adapter)[-1].data["function"] == 15
    c.write_coil(0, True, device_id=101)
    tick(sim)
    assert sim.crushers["CRUSHER-01"].running


def test_device_refusal_is_reported(rig):
    sim, adapter, _, c = rig
    sim.gates["GATE-01"].state = "fault"  # a gate in fault refuses commands
    c.write_coil(0, True, device_id=1)
    tick(sim)
    assert writes(adapter)[0].data["result"] == "refused_by_device"


def test_read_only_and_unmapped_writes_are_exceptions_and_logged(rig):
    sim, adapter, _, c = rig
    assert c.write_coil(0, True, device_id=201).exception_code == 2  # tower: nothing writable
    assert c.write_register(0, 5, device_id=1).exception_code == 2  # all registers are read-only
    assert c.write_coil(5, True, device_id=1).exception_code == 2  # address not mapped
    tick(sim)
    assert [e.data["result"] for e in writes(adapter)] == ["illegal_address"] * 3
    assert not sim.gates["GATE-01"].cmd_open
    assert c.read_input_registers(0, count=1, device_id=99).exception_code == 0x0B  # no such unit


def test_malformed_requests_get_exceptions_or_a_closed_connection(rig):
    _, _, bridge, _ = rig

    def exchange(frame):
        with socket.create_connection(("127.0.0.1", bridge.port), timeout=2) as s:
            s.sendall(frame)
            return s.recv(64)
    zero_qty = struct.pack(">HHHBBHH", 1, 0, 6, 201, 4, 0, 0)
    assert exchange(zero_qty)[7:9] == bytes([0x84, 0x03])  # illegal data value
    unknown_fc = struct.pack(">HHHBB", 1, 0, 2, 201, 0x2B)
    assert exchange(unknown_fc)[7:9] == bytes([0xAB, 0x01])  # illegal function
    assert exchange(struct.pack(">HHHBBHH", 1, 7, 6, 201, 4, 0, 1)) == b""  # protocol id not 0: closed


def test_no_client_changes_nothing_golden_output_still_matches(tmp_path):
    bridge = FieldbusBridge(port=0)
    bridge.start()
    try:
        assert _digest(tmp_path / "a.jsonl", bridge=bridge) == GOLDEN_SHA256
    finally:
        bridge.close()


def test_a_journalled_run_replays_to_identical_bytes(tmp_path):
    def run(out, bridge, client=None):
        ad = JsonlAdapter(out, stdout=False)
        sim = make(ad, bridge)
        for t in range(120):
            if client and t == 30:
                client.write_coil(0, True, device_id=1)
            if client and t == 60:
                client.write_coil(0, False, device_id=101)
            if client and t == 90:
                client.write_coil(0, True, device_id=201)  # illegal, still journalled
            tick(sim)
        ad.close()

    journal = tmp_path / "journal.jsonl"
    live = FieldbusBridge(port=0, journal=journal)
    live.start()
    client = ModbusTcpClient("127.0.0.1", port=live.port, timeout=3, retries=0)
    client.connect()
    run(tmp_path / "live.jsonl", live, client)
    client.close()
    live.close()
    replay = FieldbusBridge(replay=journal)
    run(tmp_path / "replay.jsonl", replay)
    replay.close()
    assert (tmp_path / "live.jsonl").read_bytes() == (tmp_path / "replay.jsonl").read_bytes()
    assert (tmp_path / "live.jsonl").read_text().count('"modbus_write"') == 3


def test_unsafe_bind_and_speed_combinations_are_refused(capsys):
    assert FieldbusBridge().host == "127.0.0.1" and not FieldbusBridge().exposed  # loopback by default
    assert FieldbusBridge(host="192.168.56.1", serve=False).exposed
    for host in ("0.0.0.0", "::", ""):
        with pytest.raises(ValueError, match="all interfaces"):
            FieldbusBridge(host=host)
    assert main(["live", str(FIX / "scenario_baseline.yaml"), "--modbus", "--modbus-host", "0.0.0.0"]) == 1
    assert main(["run", str(FIX / "scenario_baseline.yaml"), "--modbus", "--quiet"]) == 1  # scenario speed is 0
    assert "paced run" in capsys.readouterr().err


def test_run_scenario_accepts_a_bridge(tmp_path):
    run_scenario(FIX / "scenario_baseline.yaml", out=tmp_path / "x.jsonl", stdout=False, site=SITE, duration_s=5,
                 bridge=None)
