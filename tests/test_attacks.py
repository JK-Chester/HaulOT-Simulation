"""Attack tooling: the address guard (no network, must fail closed), and the dataset-mode journal generators
(no network either — pure data, replayed through the existing Modbus replay mechanism)."""
import ipaddress
import json

import pytest
import yaml

from attacks import common, journal
from detections import datasets
from haulsim.output.modbus import FieldbusBridge
from haulsim.sim import run_scenario
from tests.conftest import FIX, SITE

# ---------- address guard ----------

@pytest.mark.parametrize("addr", ["example.com", "not-an-ip", "", "2001:db8::g"])
def test_guard_refuses_hostnames_and_garbage(addr):
    with pytest.raises(common.GuardError):
        common.check_address(addr)


@pytest.mark.parametrize("addr", ["0.0.0.0", "255.255.255.255", "224.0.0.1", "169.254.1.1", "::", "ff02::1"])
def test_guard_refuses_wildcard_broadcast_multicast_link_local(addr):
    with pytest.raises(common.GuardError):
        common.check_address(addr)


@pytest.mark.parametrize("addr", ["8.8.8.8", "1.1.1.1", "203.0.113.5"])
def test_guard_refuses_public_addresses_even_with_allow_net(addr):
    with pytest.raises(common.GuardError):
        common.check_address(addr, allow_nets=["0.0.0.0/0"])
    with pytest.raises(common.GuardError):  # a public range can never be named as the allowed network either
        common.check_address(addr, allow_nets=[f"{addr}/32"])


def test_guard_allows_loopback_with_no_flags():
    assert common.check_address("127.0.0.1") == ipaddress.ip_address("127.0.0.1")
    assert common.check_address("::1") == ipaddress.ip_address("::1")


def test_guard_refuses_private_address_with_no_allow_net():
    with pytest.raises(common.GuardError, match="not loopback"):
        common.check_address("192.168.56.10")


def test_guard_allows_private_address_inside_a_named_allow_net():
    assert common.check_address("192.168.56.10", allow_nets=["192.168.56.0/24"]) == \
        ipaddress.ip_address("192.168.56.10")


def test_guard_refuses_private_address_outside_the_named_network():
    with pytest.raises(common.GuardError, match="not inside"):
        common.check_address("192.168.57.10", allow_nets=["192.168.56.0/24"])


def test_window_limits():
    common.check_window(0, 1)  # does not raise
    with pytest.raises(common.GuardError):
        common.check_window(-1, 1)
    with pytest.raises(common.GuardError):
        common.check_window(0, common.MAX_DURATION_S + 1)
    with pytest.raises(common.GuardError):
        common.check_window(0, common.MAX_FLOOD_S + 1, flood=True)  # the flood ceiling is tighter


# ---------- journal generators: pure, deterministic, no network ----------

def test_generators_are_pure_and_deterministic():
    a = journal.gate_hold_open(1, 300, 60)
    b = journal.gate_hold_open(1, 300, 60)
    assert a == b and a  # same input, same output, and it actually produced something
    assert all(rec["function"] == 5 and rec["address"] == 0 and rec["value"] == 1 for _, rec in a)
    assert all(t % 5 == 0 for t, _ in a)  # repeats inside the gate's hold-open window


def test_crusher_stop_writes_stop_then_restore():
    entries = journal.crusher_stop(101, 300, 100)
    (t0, r0), (t1, r1) = entries
    assert (t0, r0["value"]) == (300, 0) and (t1, r1["value"]) == (400, 1)
    assert journal.crusher_stop(101, 300, 100, restore=False) == [(300, r0)]


def test_setpoint_tamper_writes_holding_register_0_scaled_and_restores():
    (t0, r0), (t1, r1) = journal.setpoint_tamper(101, 300, 100, value_pct=20, restore_pct=85.0)
    assert (t0, r0["function"], r0["address"], r0["value"]) == (300, 6, 0, 200)
    assert (t1, r1["value"]) == (400, 850)


def test_command_replay_repeats_the_sequence_each_period():
    entries = journal.command_replay(0, 45, period_s=20, sequence=((1, 5, 0, 1),))
    assert [t for t, _ in entries] == [0, 20, 40]


def test_attacker_and_hmi_client_labels_are_distinct_and_non_routable():
    assert journal.ATTACKER != journal.HMI
    import ipaddress as ip
    assert ip.ip_address(journal.ATTACKER) in ip.ip_network("198.51.100.0/24")  # RFC 5737 TEST-NET-2: documentation only


def test_write_journal_matches_the_bridge_replay_format(tmp_path):
    p = tmp_path / "j.jsonl"
    journal.write_journal(p, [(10, {"unit": 1, "function": 5, "address": 0, "value": 1, "client": "x", "illegal": False})])
    rec = json.loads(p.read_text().splitlines()[0])
    assert rec == {"epoch": 1, "tick": 10, "unit": 1, "function": 5, "address": 0, "value": 1, "client": "x",
                   "illegal": False}


def test_entries_are_written_in_tick_order_even_if_built_out_of_order(tmp_path):
    p = tmp_path / "j.jsonl"
    journal.write_journal(p, [(20, {"unit": 1, "function": 5, "address": 0, "value": 0, "client": "x", "illegal": False}),
                              (10, {"unit": 1, "function": 5, "address": 0, "value": 1, "client": "x", "illegal": False})])
    ticks = [json.loads(line)["tick"] for line in p.read_text().splitlines()]
    assert ticks == sorted(ticks)


# ---------- dataset-mode replay: the journal actually changes the device, and labels land correctly ----------

def _run_attack(tmp_path, attacks, journal_entries):
    sc = yaml.safe_load((FIX / "scenario_baseline.yaml").read_text(encoding="utf-8"))
    sc.update(seed=42, duration_s=500, attacks=attacks)
    p = tmp_path / "scenario.yaml"
    p.write_text(yaml.safe_dump(sc), encoding="utf-8")
    jpath = tmp_path / "journal.jsonl"
    journal.write_journal(jpath, journal_entries)
    bridge = FieldbusBridge(replay=str(jpath), serve=False)
    out = tmp_path / "out.jsonl"
    run_scenario(p, out=out, stdout=False, site=SITE, bridge=bridge)
    return [json.loads(line) for line in out.read_text().splitlines()]


def test_gate_hold_open_journal_actually_opens_the_gate_and_is_labelled(tmp_path):
    ev = _run_attack(tmp_path, [{"at": 300, "type": "gate_hold_open", "target": "GATE-01", "duration": 60}],
                     journal.gate_hold_open(1, 300, 60))
    assert any(e["type"] == "attack_injected" and e["data"]["attack_type"] == "gate_hold_open" for e in ev)
    assert any(e["type"] == "attack_cleared" for e in ev)
    assert not any(e["type"] in ("fault_injected", "fault_cleared") for e in ev)
    writes = [e for e in ev if e["type"] == "modbus_write"]
    assert writes and all(w["data"]["result"] == "applied" for w in writes)
    assert any(e["type"] == "state_change" and e["source"] == "GATE-01" and e["data"].get("to") == "opening"
              for e in ev)


def test_attack_labels_go_to_the_labels_file_not_telemetry(tmp_path):
    ev = _run_attack(tmp_path, [{"at": 300, "type": "crusher_stop", "target": "CRUSHER-01", "duration": 60}],
                     journal.crusher_stop(101, 300, 60))
    full = tmp_path / "full.jsonl"
    full.write_text("\n".join(json.dumps(e) for e in ev) + "\n", encoding="utf-8")
    tel, lab = tmp_path / "t.jsonl", tmp_path / "l.jsonl"
    datasets.split(full, tel, lab)
    tel_types = {json.loads(line)["type"] for line in tel.read_text().splitlines()}
    lab_types = {json.loads(line)["type"] for line in lab.read_text().splitlines()}
    assert "attack_injected" in lab_types and "attack_injected" not in tel_types
    assert "modbus_write" in tel_types  # evidence, not ground truth: a monitor would see this
