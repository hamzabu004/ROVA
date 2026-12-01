from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field

from ..config import VERSION
from ..db import Device, session, utcnow
from ..netinfo import lan_ipv4_addresses
from ..state import AppState, get_state, require_admin, require_device

router = APIRouter()


class HeartbeatIn(BaseModel):
    device_id: str = Field(min_length=1, max_length=64)
    battery_v: float | None = None
    app_version: str | None = Field(default=None, max_length=32)


@router.post("/device/heartbeat", dependencies=[Depends(require_device)])
async def heartbeat(body: HeartbeatIn, state: AppState = Depends(get_state)) -> dict:
    """Called by the phone app every 2 s. The car counts as active while these keep arriving."""
    state.device.beat(body.device_id, body.battery_v, body.app_version)
    with session(state.engine) as db:
        row = db.get(Device, body.device_id) or Device(device_id=body.device_id)
        row.last_seen_at = utcnow()
        row.battery_v = body.battery_v
        row.app_version = body.app_version
        db.add(row)
        db.commit()
    await state.publish_status_if_changed()
    return {"ok": True, "next_in_s": 2, "timeout_s": state.settings.heartbeat_timeout_s}


@router.get("/device/status", dependencies=[Depends(require_admin)])
def device_status(state: AppState = Depends(get_state)) -> dict:
    return state.device_status()


class SimulatorIn(BaseModel):
    enabled: bool
    speed: float = Field(default=1.0, ge=0.5, le=10.0)
    unreadable_room_id: str | None = None


def _sim_settings(state: AppState) -> dict:
    return {"enabled": state.sim.enabled, "speed": state.sim.speed, "unreadable_room_id": state.sim.unreadable_room_id}


@router.get("/simulator", dependencies=[Depends(require_admin)])
def get_simulator(state: AppState = Depends(get_state)) -> dict:
    return _sim_settings(state)


@router.put("/simulator", dependencies=[Depends(require_admin)])
async def put_simulator(body: SimulatorIn, state: AppState = Depends(get_state)) -> dict:
    if body.enabled and not state.sim.enabled and state.device.phone_online():
        raise HTTPException(status.HTTP_409_CONFLICT, "The real phone is connected. Stop it before using the simulated car.")
    if body.unreadable_room_id and body.unreadable_room_id not in state.sim.room_by_id:
        raise HTTPException(422, f"Unknown room {body.unreadable_room_id}.")
    was_enabled = state.sim.enabled
    await state.sim.configure(enabled=body.enabled, speed=body.speed, unreadable_room_id=body.unreadable_room_id)
    if body.enabled and not was_enabled:
        await state.hub.broadcast(state.sim.patrol_msg())
        await state.hub.broadcast(state.sim.position_msg())
    await state.publish_status_if_changed()
    return _sim_settings(state)


@router.get("/settings", dependencies=[Depends(require_admin)])
def settings_info(request: Request, state: AppState = Depends(get_state)) -> dict:
    port = request.url.port or 8000
    addresses = lan_ipv4_addresses()
    return {
        "version": VERSION,
        "lan_addresses": addresses,
        "phone_urls": [f"http://{a}:{port}" for a in addresses],
        "device_token": state.settings.device_token,
        "heartbeat_timeout_s": state.settings.heartbeat_timeout_s,
        "admin_password_is_default": state.settings.admin_password_is_default,
        "data_dir": str(state.settings.data_dir),
        "simulator": _sim_settings(state),
    }
