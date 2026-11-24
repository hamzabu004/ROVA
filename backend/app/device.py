"""Who is driving: the real phone (heartbeats), the simulated car, or nobody."""

from __future__ import annotations

import time
from dataclasses import dataclass

from .db import iso, utcnow


@dataclass
class Heartbeat:
    device_id: str
    received_monotonic: float
    received_at: str
    battery_v: float | None
    app_version: str | None


class DeviceTracker:
    def __init__(self, timeout_s: float):
        self.timeout_s = timeout_s
        self.last: Heartbeat | None = None

    def beat(self, device_id: str, battery_v: float | None, app_version: str | None) -> Heartbeat:
        self.last = Heartbeat(device_id, time.monotonic(), iso(utcnow()), battery_v, app_version)
        return self.last

    def phone_online(self) -> bool:
        return self.last is not None and (time.monotonic() - self.last.received_monotonic) <= self.timeout_s

    def status(self, simulator_enabled: bool) -> dict:
        last = self.last
        base = {
            "type": "device_status",
            "heartbeat_timeout_s": self.timeout_s,
            "last_seen_at": last.received_at if last else None,
            "seconds_since_seen": round(time.monotonic() - last.received_monotonic, 1) if last else None,
            "device_id": last.device_id if last else None,
            "battery_v": last.battery_v if last else None,
            "app_version": last.app_version if last else None,
        }
        if self.phone_online():
            return {**base, "state": "online", "source": "phone"}
        if simulator_enabled:
            return {**base, "state": "simulated", "source": "simulator"}
        return {**base, "state": "offline", "source": None}
