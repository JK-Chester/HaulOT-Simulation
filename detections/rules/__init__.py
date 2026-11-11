"""Rule registry: R01 to R07."""

from .base import Rule
from .r01_tower_outage import TowerOutage
from .r02_r03_heartbeat import HeartbeatCluster, SingleTruckHeartbeat
from .r04_degradation import Degradation
from .r05_gate import GateAnomaly
from .r06_r07 import CrusherInconsistency, FleetStall

ALL: dict[str, type[Rule]] = {c.id: c for c in (TowerOutage, HeartbeatCluster, SingleTruckHeartbeat, Degradation,
                                                GateAnomaly, CrusherInconsistency, FleetStall)}

__all__ = ["ALL", "Rule"]
