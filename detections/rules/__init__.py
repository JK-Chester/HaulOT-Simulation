"""Rule registry: R01 to R09."""

from .base import Rule
from .r01_tower_outage import TowerOutage
from .r02_r03_heartbeat import HeartbeatCluster, SingleTruckHeartbeat
from .r04_degradation import Degradation
from .r05_gate import GateAnomaly
from .r06_r07 import CrusherInconsistency, FleetStall
from .r08_modbus_client import ModbusWriteFromUnknownClient
from .r09_telemetry_frozen import TelemetryPositionFrozen

ALL: dict[str, type[Rule]] = {c.id: c for c in (TowerOutage, HeartbeatCluster, SingleTruckHeartbeat, Degradation,
                                                GateAnomaly, CrusherInconsistency, FleetStall,
                                                ModbusWriteFromUnknownClient, TelemetryPositionFrozen)}

__all__ = ["ALL", "Rule"]
