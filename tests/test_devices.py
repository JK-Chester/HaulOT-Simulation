from haulsim.devices.crusher import CrusherBin
from haulsim.devices.gate import BoomGate
from haulsim.devices.tower import CommsTower
from haulsim.faults import FaultScheduler
from haulsim.models import Fault


def fault(type_, target, **kw):
    return Fault(id="F01", at=0, type=type_, target=target, **kw)


def run(dev, secs, start=0):
    for t in range(start, start + secs):
        dev.tick(float(t), 1.0)


def test_gate_opens_closes_and_interlocks():
    g = BoomGate("GATE-X", transition_s=4, hold_open_s=8)
    run(g, 1)
    assert g.state == "closed" and not g.is_open
    g.handle_command("open")
    run(g, 6)
    assert g.state == "open" and g.is_open
    g.vehicle_present = True
    run(g, 1, start=6)
    assert g.handle_command("close") is False  # interlock
    g.vehicle_present = False
    run(g, 20, start=6)
    assert g.state == "closed"


def test_gate_stuck_closed_blocks_and_clears():
    g = BoomGate("GATE-X")
    f = fault("gate_stuck_closed", "GATE-X")
    g.apply_fault(f)
    g.tick(0, 1)
    assert g.blocked_by_fault() and g.fault_code == 1 and not g.handle_command("open")
    g.clear_fault(f)
    g.tick(1, 1)
    assert not g.blocked_by_fault() and g.state != "fault" and g.fault_code == 0


def test_gate_stuck_open_is_passable():
    g = BoomGate("GATE-X")
    g.apply_fault(fault("gate_stuck_open", "GATE-X"))
    g.tick(0, 1)
    assert g.is_open and not g.blocked_by_fault()


def test_tower_faults_apply_and_clear():
    t = CommsTower("TWR-X", -29, 122, 1000, seed=1)
    run(t, 3)
    assert t.status == "up" and t.deliver_heartbeat() in (True, False)
    down, spike = fault("tower_down", "TWR-X"), fault("latency_spike", "TWR-X", value_ms=800)
    t.apply_fault(down)
    t.tick(3, 1)
    assert t.status == "down" and not t.deliver_heartbeat()
    t.clear_fault(down)
    t.apply_fault(spike)
    t.tick(4, 1)
    assert t.status == "degraded" and t.latency_ms > 800 and not t.deliver_heartbeat()
    t.clear_fault(spike)
    t.tick(5, 1)
    assert t.status == "up" and t.latency_ms < 200


def test_crusher_fills_blocks_and_full_fault():
    c = CrusherBin("C", capacity_t=400, processing_tph=0, high_level_pct=50)
    events = []
    c.emit = lambda t, d: events.append((t, d))
    assert c.can_accept(200)
    c.add(200)
    c.add(200)
    c.tick(0, 1)
    assert not c.can_accept(1) and c.status == "full"
    assert any(t == "alarm" and d["active"] for t, d in events)
    c2 = CrusherBin("C2")
    f = fault("crusher_full", "C2")
    c2.apply_fault(f)
    c2.tick(0, 1)
    assert not c2.can_accept(1) and c2.level_pct == 100
    c2.clear_fault(f)
    c2.tick(1, 1)
    assert c2.can_accept(1) and c2.level_pct == 0


def test_scheduler_logs_start_and_end():
    g = BoomGate("GATE-X")
    out = []
    s = FaultScheduler([fault("gate_stuck_closed", "GATE-X", duration=5)], {"GATE-X": g},
                       lambda t, src, d: out.append((t, src)))
    for t in range(8):
        s.tick(float(t))
    assert out == [("fault_injected", "GATE-X"), ("fault_cleared", "GATE-X")]
    assert not g.faults
