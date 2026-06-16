from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Optional


class ConnectionQuality(str, Enum):
    GOOD = "good"
    DEGRADED = "degraded"
    CRITICAL = "critical"
    OFFLINE = "offline"
    UNKNOWN = "unknown"

    @property
    def label_uk(self) -> str:
        return {
            ConnectionQuality.GOOD: "Добре",
            ConnectionQuality.DEGRADED: "Погіршено",
            ConnectionQuality.CRITICAL: "Критично",
            ConnectionQuality.OFFLINE: "Офлайн",
            ConnectionQuality.UNKNOWN: "Невідомо",
        }[self]

    @property
    def color(self) -> str:
        return {
            ConnectionQuality.GOOD: "#2ecc71",
            ConnectionQuality.DEGRADED: "#f39c12",
            ConnectionQuality.CRITICAL: "#e67e22",
            ConnectionQuality.OFFLINE: "#e74c3c",
            ConnectionQuality.UNKNOWN: "#95a5a6",
        }[self]


@dataclass
class Host:
    id: int
    address: str
    display_name: str = ""
    enabled: bool = True
    paused: bool = False
    sort_order: int = 0
    created_at: str = ""
    use_custom_settings: bool = False
    threshold_good: int = 0
    threshold_degraded: int = 0
    threshold_critical: int = 0

    @property
    def title(self) -> str:
        return self.display_name.strip() or self.address


@dataclass
class HostSnapshot:
    host_id: int
    quality: ConnectionQuality = ConnectionQuality.UNKNOWN
    latency_ms: Optional[int] = None
    packet_loss: float = 0.0
    last_check: Optional[datetime] = None
    last_error: str = ""


@dataclass
class HourlyStat:
    hour_start: str
    sample_count: int
    success_count: int
    latency_sum: Optional[int]

    @property
    def avg_latency(self) -> Optional[float]:
        if self.success_count and self.latency_sum is not None:
            return self.latency_sum / self.success_count
        return None

    @property
    def loss_percent(self) -> float:
        if not self.sample_count:
            return 0.0
        return max(0.0, 100.0 * (1.0 - self.success_count / self.sample_count))


@dataclass
class RouteHop:
    hop: int
    address: str
    latency_ms: Optional[int] = None


def classify_latency(
    latency_ms: Optional[int],
    *,
    success: bool,
    good: int,
    degraded: int,
    critical: int,
) -> ConnectionQuality:
    if not success or latency_ms is None:
        return ConnectionQuality.OFFLINE
    if latency_ms <= good:
        return ConnectionQuality.GOOD
    if latency_ms <= degraded:
        return ConnectionQuality.DEGRADED
    if latency_ms <= critical:
        return ConnectionQuality.CRITICAL
    return ConnectionQuality.CRITICAL
