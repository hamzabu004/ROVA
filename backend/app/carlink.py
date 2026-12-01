"""Where console commands go.

`CarLink` is the single interface the `/commands` route talks to. `SimulatedCar` stands in for the
robot until the phone app connects; `PhoneLink` is the placeholder for the WebSocket link from the
full backend plan (section 4.3). The simulator emits the same patrol state names as the real
patrol (docs/PHASE1_CONTRACTS.md, section 2), so the console does not change when the phone arrives.
"""

from __future__ import annotations

import asyncio
import math
from dataclasses import dataclass
from datetime import datetime, timezone

from .hub import ConsoleHub

ACTIVE_STATES = {
    "SyncingMap", "MovingToDoor", "ArrivedEstimate", "ReadingPlate", "VerifyingPlace",
    "InspectingDoor", "RecordingEvidence", "UncertainLocation", "NextOrHome", "ReturningHome",
    "ManualTakeover",
}

# Rotating fake doorway results so the console shows the different outcome types.
FAKE_RESULTS = [
    {"door_state": "open", "occupancy": "no_one_visible", "occupant_count": 0, "whole_room_visible": False,
     "lights": "on", "projector": "off", "confidence": 0.86},
    {"door_state": "closed", "occupancy": "cannot_determine", "occupant_count": None, "whole_room_visible": False,
     "lights": "light_under_door", "projector": "cannot_determine", "confidence": 0.74},
    {"door_state": "open", "occupancy": "occupied", "occupant_count": 3, "whole_room_visible": False,
     "lights": "on", "projector": "on", "confidence": 0.91},
    {"door_state": "open", "occupancy": "empty", "occupant_count": 0, "whole_room_visible": True,
     "lights": "off", "projector": "off", "confidence": 0.88},
]


@dataclass
class CommandOutcome:
    accepted: bool
    message: str
    code: str = "accepted"  # accepted | rejected | not_ready


class CarLink:
    name = "base"

    async def handle(self, cmd: dict) -> CommandOutcome:  # pragma: no cover - interface
        raise NotImplementedError


class PhoneLink(CarLink):
    """The real phone. Heartbeats work now; the command channel arrives with the full plan."""

    name = "phone"

    async def handle(self, cmd: dict) -> CommandOutcome:
        return CommandOutcome(
            False,
            "The phone is active, but the phone command channel is not built yet (full backend plan, section 4.3).",
            "not_ready",
        )


class SimulatedCar(CarLink):
    name = "simulated"
    BASE_SPEED_MPS = 1.2
    TURN_STEP_DEG = 15.0
    MANUAL_STEP_M = 0.1
    TICK_S = 0.1

    def __init__(self, hub: ConsoleHub, rooms_cfg: dict):
        self.hub = hub
        self.rooms = sorted(rooms_cfg["rooms"], key=lambda r: r["position_m"])
        self.room_by_id = {r["id"]: r for r in self.rooms}
        self.corridor_length_m = float(rooms_cfg["corridor_length_m"])
        self.half_width_m = float(rooms_cfg.get("corridor_width_m", 2.0)) / 2 - 0.2
        self.enabled = False
        self.speed = 1.0
        self.unreadable_room_id: str | None = None
        self._reset_pose()
        self._reset_patrol()
        self._task: asyncio.Task | None = None
        self._resume = asyncio.Event()
        self._resume.set()

    # ---------------------------------------------------------------- state
    def _reset_pose(self) -> None:
        self.x, self.y, self.heading = 0.0, 0.0, 0.0

    def _reset_patrol(self) -> None:
        self.state = "Idle"
        self.control = "autonomous"
        self.patrol_id: str | None = None
        self.current_room_id: str | None = None
        self.room_status: list[dict] = []
        self._state_before_takeover: str | None = None

    @property
    def patrol_active(self) -> bool:
        return self.state in ACTIVE_STATES

    @property
    def paused(self) -> bool:
        return not self._resume.is_set()

    def patrol_msg(self) -> dict:
        return {
            "type": "patrol_state",
            "simulated": True,
            "patrol_id": self.patrol_id,
            "state": self.state,
            "control": self.control,
            "current_room_id": self.current_room_id,
            "rooms": self.room_status,
        }

    def position_msg(self) -> dict:
        return {
            "type": "car_position",
            "simulated": True,
            "x_m": round(self.x, 3),
            "y_m": round(self.y, 3),
            "heading_deg": round(self.heading % 360, 1),
            "corridor_length_m": self.corridor_length_m,
        }

    async def _set_state(self, state: str, room_id: str | None = None) -> None:
        self.state = state
        if room_id is not None:
            self.current_room_id = room_id
        await self.hub.broadcast(self.patrol_msg())

    async def _emit_position(self) -> None:
        await self.hub.broadcast(self.position_msg())

    def _room_entry(self, room_id: str) -> dict:
        return next(r for r in self.room_status if r["room_id"] == room_id)

    # ---------------------------------------------------------------- settings
    async def configure(self, *, enabled: bool, speed: float, unreadable_room_id: str | None) -> None:
        self.speed = speed
        self.unreadable_room_id = unreadable_room_id
        if self.enabled and not enabled:
            await self.shutdown(reason="Simulated car switched off.")
        self.enabled = enabled

    async def shutdown(self, reason: str) -> None:
        await self._cancel_task()
        self._reset_patrol()
        self._reset_pose()
        self.enabled = False
        await self.hub.broadcast(self.patrol_msg())
        await self._emit_position()
        await self.hub.log(reason, "warn", "simulator")

    async def _cancel_task(self) -> None:
        task, self._task = self._task, None
        self._resume.set()
        if task and not task.done():
            task.cancel()
            try:
                await task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass

    # ---------------------------------------------------------------- commands
    async def handle(self, cmd: dict) -> CommandOutcome:
        kind = cmd["type"]
        handler = getattr(self, f"_cmd_{kind}", None)
        if handler is None:
            return CommandOutcome(False, f"Unknown command {kind}.", "rejected")
        return await handler(cmd)

    async def _cmd_start_patrol(self, cmd: dict) -> CommandOutcome:
        if self.patrol_active:
            return CommandOutcome(False, "A patrol is already running. Cancel it first.", "rejected")
        room_ids = [r["id"] for r in self.rooms if r["id"] in set(cmd["room_ids"])]
        self._reset_patrol()
        self.patrol_id = "sim_" + datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        self.room_status = [
            {"room_id": rid, "plate": self.room_by_id[rid]["plate"], "status": "pending",
             "plate_read": None, "result": None, "simulated": True}
            for rid in room_ids
        ]
        self._task = asyncio.create_task(self._run_patrol(room_ids))
        names = ", ".join(self.room_by_id[r]["plate"] for r in room_ids)
        return CommandOutcome(True, f"Simulated patrol {self.patrol_id} started: {names}.")

    async def _cmd_cancel_patrol(self, cmd: dict) -> CommandOutcome:
        if not self.patrol_active:
            return CommandOutcome(False, "No patrol is running.", "rejected")
        await self._end_patrol("Cancelled", "Patrol cancelled by the operator.")
        return CommandOutcome(True, "Patrol cancelled. The car stopped where it is.")

    async def _cmd_takeover(self, cmd: dict) -> CommandOutcome:
        if not self.patrol_active:
            return CommandOutcome(False, "No patrol to take over. While idle you can drive with the pad directly.", "rejected")
        if self.paused:
            return CommandOutcome(False, "You already have manual control.", "rejected")
        self._resume.clear()
        self._state_before_takeover = self.state
        self.control = "manual"
        await self._set_state("ManualTakeover")
        return CommandOutcome(True, "Manual control taken. The patrol is paused.")

    async def _cmd_handback(self, cmd: dict) -> CommandOutcome:
        if not self.paused:
            return CommandOutcome(False, "You do not have manual control.", "rejected")
        self.control = "autonomous"
        await self._set_state(self._state_before_takeover or "MovingToDoor")
        self._resume.set()
        return CommandOutcome(True, "Control handed back. The patrol continues from where the car is now.")

    async def _cmd_manual_drive(self, cmd: dict) -> CommandOutcome:
        if self.patrol_active and not self.paused:
            return CommandOutcome(False, "The car is driving itself. Take over first.", "rejected")
        direction = cmd["direction"]
        if direction in ("left", "right"):
            self.heading += self.TURN_STEP_DEG if direction == "left" else -self.TURN_STEP_DEG
        else:
            sign = 1.0 if direction == "forward" else -1.0
            rad = math.radians(self.heading)
            self.x = min(max(self.x + sign * self.MANUAL_STEP_M * math.cos(rad), 0.0), self.corridor_length_m)
            self.y = min(max(self.y + sign * self.MANUAL_STEP_M * math.sin(rad), -self.half_width_m), self.half_width_m)
        await self._emit_position()
        return CommandOutcome(True, f"Drive {direction}.")

    async def _cmd_stop(self, cmd: dict) -> CommandOutcome:
        return CommandOutcome(True, "Stopped.")

    async def _cmd_estop(self, cmd: dict) -> CommandOutcome:
        if self.patrol_active:
            await self._end_patrol("Cancelled", "EMERGENCY STOP: patrol cancelled.", level="error")
        else:
            await self._cancel_task()
            await self.hub.log("EMERGENCY STOP.", "error", "simulator")
        return CommandOutcome(True, "Emergency stop. All motion halted.")

    async def _cmd_return_home(self, cmd: dict) -> CommandOutcome:
        was_patrol = self.patrol_active
        await self._cancel_task()
        self.control = "autonomous"
        for entry in self.room_status:
            if entry["status"] in ("pending", "in_progress"):
                entry["status"] = "skipped"
        if not was_patrol:
            self.patrol_id = None
            self.room_status = []
        self._task = asyncio.create_task(self._run_return_home(early=was_patrol))
        return CommandOutcome(True, "Returning to the home spot.")

    # ---------------------------------------------------------------- motion helpers
    async def _tick(self) -> None:
        await self._resume.wait()  # blocks while the operator has manual control
        await asyncio.sleep(self.TICK_S)
        await self._resume.wait()

    async def _wait(self, seconds: float) -> None:
        remaining = seconds / max(self.speed, 0.1)
        while remaining > 0:
            await self._tick()
            remaining -= self.TICK_S

    async def _drive_to(self, x_target: float, y_target: float = 0.0) -> None:
        while True:
            dx, dy = x_target - self.x, y_target - self.y
            dist = math.hypot(dx, dy)
            if dist < 0.02:
                self.x, self.y = x_target, y_target
                await self._emit_position()
                return
            self.heading = math.degrees(math.atan2(dy, dx))
            step = min(dist, self.BASE_SPEED_MPS * self.speed * self.TICK_S)
            self.x += step * dx / dist
            self.y += step * dy / dist
            await self._emit_position()
            await self._tick()

    async def _face(self, heading: float) -> None:
        self.heading = heading
        await self._emit_position()

    # ---------------------------------------------------------------- patrol
    async def _run_patrol(self, room_ids: list[str]) -> None:
        try:
            await self.hub.log(f"Simulated patrol {self.patrol_id} started.", source="simulator")
            await self._set_state("SyncingMap")
            await self._wait(0.5)
            for index, room_id in enumerate(room_ids):
                room = self.room_by_id[room_id]
                entry = self._room_entry(room_id)
                entry["status"] = "in_progress"
                await self._set_state("MovingToDoor", room_id)
                await self._drive_to(room["position_m"], 0.0)
                await self._set_state("ArrivedEstimate")
                await self._face(90.0 if room["door_side"] == "left" else -90.0)
                await self._wait(0.3)

                await self._set_state("ReadingPlate")
                await self._wait(1.0)
                unreadable = room_id == self.unreadable_room_id
                entry["plate_read"] = None if unreadable else room["plate"]
                await self._set_state("VerifyingPlace")
                await self._wait(0.5)

                if unreadable:
                    entry["status"] = "uncertain"
                    await self._set_state("UncertainLocation")
                    await self.hub.log(
                        f"Plate unreadable at the {room['plate']} stop. Simulated: skipping it for review.",
                        "warn", "simulator",
                    )
                    await self._wait(2.0)
                else:
                    await self._set_state("InspectingDoor")
                    await self._wait(1.0)
                    entry["result"] = dict(FAKE_RESULTS[index % len(FAKE_RESULTS)])
                    await self._set_state("RecordingEvidence")
                    await self._wait(0.3)
                    entry["status"] = "done"
                    await self.hub.log(f"{room['plate']}: {_summarise(entry['result'])} (SIMULATED)", source="simulator")

                await self._set_state("NextOrHome")
                await self._wait(0.2)

            await self._set_state("ReturningHome", None)
            await self._drive_to(0.0, 0.0)
            await self._face(0.0)
            await self._set_state("Completed", None)
            done = sum(1 for r in self.room_status if r["status"] == "done")
            await self.hub.log(f"Patrol {self.patrol_id} completed: {done} of {len(self.room_status)} rooms checked.", source="simulator")
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001
            self.state = "Failed"
            await self.hub.broadcast(self.patrol_msg())
            await self.hub.log(f"Simulator error: {exc}", "error", "simulator")

    async def _run_return_home(self, early: bool) -> None:
        try:
            await self._set_state("ReturningHome", None)
            await self._drive_to(0.0, 0.0)
            await self._face(0.0)
            if early:
                skipped = sum(1 for r in self.room_status if r["status"] == "skipped")
                await self._set_state("Completed", None)
                await self.hub.log(f"Returned home early; {skipped} room(s) skipped.", "warn", "simulator")
            else:
                await self._set_state("Idle", None)
                await self.hub.log("Car is at the home spot.", source="simulator")
        except asyncio.CancelledError:
            raise

    async def _end_patrol(self, final_state: str, message: str, level: str = "warn") -> None:
        await self._cancel_task()
        self.control = "autonomous"
        for entry in self.room_status:
            if entry["status"] in ("pending", "in_progress"):
                entry["status"] = "skipped"
        await self._set_state(final_state, None)
        await self.hub.log(message, level, "simulator")


def _summarise(result: dict) -> str:
    occupancy = result["occupancy"].replace("_", " ")
    if result["occupancy"] == "occupied" and result.get("occupant_count"):
        occupancy = f"occupied ({result['occupant_count']})"
    return f"door {result['door_state']}, {occupancy}, lights {result['lights'].replace('_', ' ')}, projector {result['projector'].replace('_', ' ')}"
