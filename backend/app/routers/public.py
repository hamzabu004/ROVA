from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel

from ..config import VERSION
from ..db import iso, utcnow
from ..state import AppState, get_state, require_admin

router = APIRouter()


@router.get("/health")
def health(state: AppState = Depends(get_state)) -> dict:
    return {
        "status": "ok",
        "service": "rova-backend",
        "version": VERSION,
        "execution_mode": "local",
        "server_time": iso(utcnow()),
        "device_state": state.device_status()["state"],
    }


class LoginIn(BaseModel):
    password: str


@router.post("/auth/login")
def login(body: LoginIn, state: AppState = Depends(get_state)) -> dict:
    token = state.sessions.login(body.password)
    if token is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Wrong password.")
    return {"token": token, "expires_in_hours": state.settings.session_hours}


@router.post("/auth/logout")
def logout(token: str = Depends(require_admin), state: AppState = Depends(get_state)) -> dict:
    state.sessions.logout(token)
    return {"ok": True}


@router.get("/rooms", dependencies=[Depends(require_admin)])
def rooms(state: AppState = Depends(get_state)) -> dict:
    return state.rooms_cfg
