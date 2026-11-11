"""Pydantic models shared across the simulation."""

from __future__ import annotations

from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class NodeType(str, Enum):
    pit_face = "pit_face"
    junction = "junction"
    ramp = "ramp"
    crusher = "crusher"
    dump = "dump"
    workshop = "workshop"
    gate_point = "gate_point"
    tower = "tower"


class Node(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    type: NodeType
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    material: Literal["ore", "waste"] | None = None  # pit_face only
    range_m: float | None = Field(default=None, gt=0)  # tower only; overrides scenario default
    name: str | None = None


class Edge(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)
    id: str
    from_: str = Field(alias="from")
    to: str
    length_m: float = Field(gt=0)
    speed_limit_kmh: float = Field(gt=0)
    grade_pct: float | None = None  # only scales speed
    one_way: bool = False
    gate_id: str | None = None  # edge is blocked while that gate is not open
    single_lane: bool = False  # at most one truck on the edge at a time


class TruckState(str, Enum):
    IDLE = "IDLE"
    TRAVEL_TO_FACE = "TRAVEL_TO_FACE"
    QUEUE = "QUEUE"
    LOADING = "LOADING"
    TRAVEL_LOADED = "TRAVEL_LOADED"
    DUMPING = "DUMPING"
    TRAVEL_EMPTY = "TRAVEL_EMPTY"
    STOPPED_SAFE = "STOPPED_SAFE"
    FAULT = "FAULT"
    MAINTENANCE = "MAINTENANCE"


class Event(BaseModel):
    ts: str
    type: str
    source: str
    data: dict[str, Any]


class FaultType(str, Enum):
    tower_down = "tower_down"
    latency_spike = "latency_spike"
    packet_loss = "packet_loss"
    gate_stuck_closed = "gate_stuck_closed"
    gate_stuck_open = "gate_stuck_open"
    heartbeat_drop = "heartbeat_drop"
    crusher_full = "crusher_full"
    # attacks (ground truth is attack_injected / attack_cleared, not fault_*)
    false_dump_permit = "false_dump_permit"  # simulator-side: crusher reports and accepts dumps while full
    telemetry_spoof = "telemetry_spoof"  # simulator-side: a truck's telemetry is frozen at what it reported at the start
    gate_hold_open = "gate_hold_open"  # label only: the effect comes from Modbus writes in the replay journal
    crusher_stop = "crusher_stop"  # label only
    setpoint_tamper = "setpoint_tamper"  # label only
    command_replay = "command_replay"  # label only
    polling_flood = "polling_flood"  # label only: reads never reach the simulation


LABEL_ONLY_ATTACKS = frozenset({"gate_hold_open", "crusher_stop", "setpoint_tamper", "command_replay",
                                "polling_flood"})
ATTACK_TYPES = LABEL_ONLY_ATTACKS | {"false_dump_permit", "telemetry_spoof"}


class Fault(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = ""  # assigned by the scenario loader (F01, F02, ...)
    at: float = Field(ge=0)
    type: FaultType
    target: str
    duration: float | None = Field(default=None, gt=0)  # None = until cleared by hand
    value_ms: float | None = None
    value_pct: float | None = None

    @model_validator(mode="after")
    def _needs_value(self) -> Fault:
        if self.type is FaultType.latency_spike and self.value_ms is None:
            raise ValueError("latency_spike needs value_ms")
        if self.type is FaultType.packet_loss and self.value_pct is None:
            raise ValueError("packet_loss needs value_pct")
        if self.type is FaultType.setpoint_tamper and self.value_pct is None:
            raise ValueError("setpoint_tamper needs value_pct")
        return self


class Zone(BaseModel):
    """Exclusion zone; polygon is a list of [lat, lon] vertices."""

    model_config = ConfigDict(extra="forbid")
    id: str
    polygon: list[tuple[float, float]] = Field(min_length=3)
    active_from: float = 0
    active_until: float | None = None
