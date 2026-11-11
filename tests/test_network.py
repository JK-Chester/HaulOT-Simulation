"""Network detections: the pcap reader, and the allowlist checker on baseline versus attack-like traffic."""
import json
import struct

import pytest

from detections.network import modbus_net
from detections.network.__main__ import main as net_main
from detections.network.pcap import requests
from tests.pcap_writer import ETHERNET, NULL, RAW, write_pcap
from tests.test_modbus import ListAdapter, make, tick

pytest.importorskip("pymodbus")
from pymodbus.client import ModbusTcpClient

from haulsim.output.modbus import FieldbusBridge

PORT = 5020
HMI, OTHER = "127.0.0.2", "127.0.0.1"


@pytest.fixture
def rig():
    bridge = FieldbusBridge(port=0)
    sim = make(ListAdapter(), bridge)
    bridge.start()
    tick(sim, 5)
    yield bridge
    bridge.close()


def sent_bytes(bridge, ops) -> list[bytes]:
    """The exact request bytes pymodbus sends to the simulator for ops(client)."""
    frames = []
    c = ModbusTcpClient("127.0.0.1", port=bridge.port, timeout=3, retries=0,
                        trace_packet=lambda sending, data: (frames.append(data) if sending else None) or data)
    assert c.connect()
    ops(c)
    c.close()
    return frames


def hmi_poll(c):  # what lab/hmi_client.py does each cycle, in small
    c.read_coils(0, count=1, device_id=1)
    c.read_discrete_inputs(0, count=1, device_id=1)
    c.read_input_registers(0, count=3, device_id=1)
    c.read_input_registers(0, count=6, device_id=201)
    c.write_coil(0, True, device_id=1)  # a legitimate gate-open request


def capture(path, frames, src, link=ETHERNET, ng=False, t0=1_700_000_000.0, extra=(), step=0.1):
    pk = [(t0 + i * step, src, 40000, "127.0.0.1", PORT, f) for i, f in enumerate(frames)]
    pk += [(t0 + 0.05, "127.0.0.1", PORT, src, 40000, b"\x00\x01\x00\x00\x00\x05\x01\x04\x02\x00\x01")]  # a response
    write_pcap(path, pk + list(extra), link, ng)
    return path


@pytest.mark.parametrize("link", [ETHERNET, NULL, RAW])
@pytest.mark.parametrize("ng", [False, True])
def test_reader_extracts_requests_for_every_format(rig, tmp_path, link, ng):
    frames = sent_bytes(rig, hmi_poll)
    reqs = list(requests(capture(tmp_path / "c.pcap", frames, HMI, link, ng), PORT))
    assert [(r.unit, r.function, r.address) for r in reqs] == [(1, 1, 0), (1, 2, 0), (1, 4, 0), (201, 4, 0), (1, 5, 0)]
    assert {r.client for r in reqs} == {HMI} and reqs[0].ts == pytest.approx(1_700_000_000.0, abs=1e-3)


def test_two_requests_in_one_segment_and_junk_are_handled(tmp_path):
    a = struct.pack(">HHHBBHH", 1, 0, 6, 1, 1, 0, 1)
    b = struct.pack(">HHHBBHH", 2, 0, 6, 1, 4, 3, 2)
    write_pcap(tmp_path / "c.pcap", [(1.0, HMI, 40000, "127.0.0.1", PORT, a + b),
                                     (2.0, HMI, 40000, "127.0.0.1", PORT, b"\xff" * 5),
                                     (3.0, HMI, 40000, "127.0.0.1", 80, a)])  # wrong port is ignored
    assert [(r.function, r.address) for r in requests(tmp_path / "c.pcap", PORT)] == [(1, 0), (4, 3)]


def test_not_a_capture_is_an_error(tmp_path):
    (tmp_path / "x.pcap").write_bytes(b"hello world, this is not a capture")
    with pytest.raises(ValueError, match="not a pcap"):
        list(requests(tmp_path / "x.pcap"))


def test_baseline_learns_and_a_second_baseline_raises_no_alerts(rig, tmp_path):
    base = capture(tmp_path / "base.pcap", sent_bytes(rig, hmi_poll) * 3, HMI)
    allow = modbus_net.learn([base], PORT)
    assert allow["clients"] == [HMI] and allow["functions"] == [1, 2, 4, 5]
    later = capture(tmp_path / "later.pcapng", sent_bytes(rig, hmi_poll) * 5, HMI, ng=True, t0=1_700_001_000.0)
    assert modbus_net.check(later, allow) == []


def test_attack_like_traffic_is_flagged_and_the_hmi_still_is_not(rig, tmp_path):
    allow = modbus_net.learn([capture(tmp_path / "b.pcap", sent_bytes(rig, hmi_poll), HMI)], PORT)

    def intruder(c):
        c.write_coil(0, True, device_id=1)  # N01: a write from a client that is not the HMI
        c.write_coil(0, False, device_id=101)
        c.read_input_registers(0, count=6, device_id=203)  # known function, new unit: N03 (the HMI never read unit 203)

    diag = struct.pack(">HHHBBHH", 9, 0, 6, 201, 8, 0, 0)  # function 8 (diagnostics): N02
    frames = sent_bytes(rig, intruder) + [diag]
    flows = capture(tmp_path / "a.pcap", frames, OTHER, extra=[
        (1_700_000_100.0, HMI, 40001, "127.0.0.1", PORT, sent_bytes(rig, hmi_poll)[0])])  # the HMI keeps polling
    alerts = modbus_net.check(flows, allow)
    assert {(a["rule_id"], a["source"]) for a in alerts} == {("N01", OTHER), ("N02", OTHER), ("N03", OTHER)}
    n01 = [a for a in alerts if a["rule_id"] == "N01"]
    assert {(a["evidence"]["unit"], a["evidence"]["function"]) for a in n01} == {(1, 5), (101, 5)}


def test_repeated_unauthorised_writes_become_one_n01_alert_with_a_count(rig, tmp_path):
    # spaced a second apart, like a real repeated-command attack (attacks/journal.py): not a flood, still N01
    allow = modbus_net.learn([capture(tmp_path / "b.pcap", sent_bytes(rig, hmi_poll), HMI)], PORT)
    flood = sent_bytes(rig, lambda c: [c.write_coil(0, True, device_id=1) for _ in range(40)])
    (alert,) = modbus_net.check(capture(tmp_path / "f.pcap", flood, OTHER, step=1.0), allow)
    assert alert["rule_id"] == "N01" and alert["evidence"]["count"] == 40


def test_a_read_burst_is_flagged_as_n04_not_flooded_with_n03(rig, tmp_path):
    base = capture(tmp_path / "b.pcap", sent_bytes(rig, hmi_poll), HMI)
    allow = modbus_net.learn([base], PORT)
    assert allow["max_rate_2s"] >= 1
    burst = sent_bytes(rig, lambda c: [c.read_input_registers(0, count=6, device_id=201) for _ in range(60)])
    alerts = modbus_net.check(capture(tmp_path / "flood.pcap", burst, OTHER, step=0.02), allow)
    n04 = [a for a in alerts if a["rule_id"] == "N04"]
    assert n04 and all(a["rule_id"] in ("N03", "N04") for a in alerts)  # a probe or two before the burst crosses in
    assert n04[0]["evidence"]["rate_2s"] > allow["max_rate_2s"]


def test_n04_does_not_fire_on_a_second_baseline(rig, tmp_path):
    allow = modbus_net.learn([capture(tmp_path / "b.pcap", sent_bytes(rig, hmi_poll), HMI)], PORT)
    later = capture(tmp_path / "later.pcap", sent_bytes(rig, hmi_poll) * 3, HMI, t0=1_700_002_000.0)
    assert modbus_net.check(later, allow) == []


def test_cli_learn_then_check(rig, tmp_path, capsys):
    base = capture(tmp_path / "b.pcap", sent_bytes(rig, hmi_poll), HMI)
    bad = capture(tmp_path / "a.pcap", sent_bytes(rig, lambda c: c.write_coil(0, True, device_id=1)), OTHER)
    allow = tmp_path / "allow.json"
    assert net_main(["learn", str(base), "-o", str(allow)]) == 0
    assert net_main(["check", str(base), "--allowlist", str(allow)]) == 0
    assert capsys.readouterr().out.strip() == ""  # the baseline itself: no alerts
    assert net_main(["check", str(bad), "--allowlist", str(allow)]) == 0
    assert json.loads(capsys.readouterr().out.splitlines()[0])["rule_id"] == "N01"
    assert net_main(["check", str(tmp_path / "missing.pcap"), "--allowlist", str(allow)]) == 1
