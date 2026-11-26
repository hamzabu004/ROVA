"use client";

import { useLive } from "@/lib/live";

export function StatusPill() {
  const { device, connected } = useLive();
  if (!connected || !device) {
    return (
      <span className="status unknown" role="status">
        <span className="dot" aria-hidden />
        Car status unknown
      </span>
    );
  }
  if (device.state === "online") {
    return (
      <span className="status online" role="status">
        <span className="dot" aria-hidden />
        Car active
        <small>
          {device.device_id}
          {device.battery_v != null ? `, ${device.battery_v.toFixed(1)} V` : ""}
        </small>
      </span>
    );
  }
  if (device.state === "simulated") {
    return (
      <span className="status simulated" role="status">
        <span className="dot" aria-hidden />
        Simulated car
      </span>
    );
  }
  return (
    <span className="status offline" role="status">
      <span className="dot" aria-hidden />
      Car not active
    </span>
  );
}
