from __future__ import annotations

import json
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, model_validator

from ..db import CommandLog, session
from ..state import AppState, get_state, require_admin

router = APIRouter()

CommandType = Literal[
    "start_patrol", "cancel_patrol", "takeover", "handback",
    "manual_drive", "stop", "estop", "return_home",
]
QUIET = {"manual_drive", "stop"}  # sent several times a second; not written to the log


class CommandIn(BaseModel):
    type: CommandType
    room_ids: list[str] | None = None
    direction: Literal["forward", "backward", "left", "right"] | None = None

    @model_validator(mode="after")
    def _check_fields(self):
        if self.type == "start_patrol" and not self.room_ids:
            raise ValueError("start_patrol needs at least one room in room_ids")
        if self.type == "manual_drive" and self.direction is None:
            raise ValueError("manual_drive needs a direction")
        return self


@router.post("/commands", dependencies=[Depends(require_admin)])
async def send_command(body: CommandIn, state: AppState = Depends(get_state)):
    cmd = body.model_dump(exclude_none=True)
    if body.type == "start_patrol":
        unknown = [r for r in body.room_ids or [] if r not in state.sim.room_by_id]
        if unknown:
            raise HTTPException(422, f"Unknown room(s): {', '.join(unknown)}")

    device = state.device_status()["state"]
    link = state.phone if device == "online" else state.sim if device == "simulated" else None

    if link is None:
        message = "Car is not active. Switch on the simulated car in Settings, or connect the phone."
        _record(state, cmd, "device_offline", None, message)
        if body.type not in QUIET:
            await state.hub.log(f"{_label(body.type)} not sent: car is not active.", "warn")
        return JSONResponse(status_code=409, content={"error": "device_offline", "detail": message})

    outcome = await link.handle(cmd)
    _record(state, cmd, outcome.code, link.name, outcome.message)
    if body.type not in QUIET or not outcome.accepted:
        level = "info" if outcome.accepted else "warn"
        await state.hub.log(f"{_label(body.type)} sent to the {link.name} car: {outcome.message}", level, "console")
    if not outcome.accepted:
        code = 503 if outcome.code == "not_ready" else 409
        return JSONResponse(status_code=code, content={"error": outcome.code, "detail": outcome.message})
    return {"status": "accepted", "target": link.name, "detail": outcome.message}


def _label(kind: str) -> str:
    return kind.replace("_", " ").capitalize()


def _record(state: AppState, cmd: dict, result: str, target: str | None, detail: str) -> None:
    if cmd["type"] in QUIET and result == "accepted":
        return
    with session(state.engine) as db:
        db.add(CommandLog(type=cmd["type"], payload_json=json.dumps(cmd), result=result, target=target, detail=detail))
        db.commit()
