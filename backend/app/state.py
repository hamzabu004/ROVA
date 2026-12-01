"""Shared application state, created once at startup."""

from __future__ import annotations

import asyncio
import json
from contextlib import suppress

from fastapi import Depends, Header, HTTPException, Request, status
from sqlmodel import select

from .carlink import PhoneLink, SimulatedCar
from .config import Settings
from .db import ModelSlot, Provider, make_engine, session
from .device import DeviceTracker
from .hub import ConsoleHub
from .providers import KIND_DEFAULT_URLS
from .security import KeyVault, SessionStore, token_matches
from .slots import SLOT_DEFS


class AppState:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.engine = make_engine(settings.data_dir)
        self.vault = KeyVault(settings.secret_key, settings.data_dir)
        self.sessions = SessionStore(settings.admin_password, settings.session_hours)
        self.hub = ConsoleHub()
        self.rooms_cfg = json.loads(settings.rooms_file.read_text(encoding="utf-8"))
        self.device = DeviceTracker(settings.heartbeat_timeout_s)
        self.sim = SimulatedCar(self.hub, self.rooms_cfg)
        self.phone = PhoneLink()
        self._last_status_key: tuple | None = None
        self._monitor: asyncio.Task | None = None
        self.hub.snapshot = self.snapshot
        self.seed()

    # ------------------------------------------------------------ seed data
    def seed(self) -> None:
        with session(self.engine) as db:
            if db.exec(select(Provider)).first() is None:
                for kind, name, key in (
                    ("nebius", "Nebius Token Factory", self.settings.nebius_api_key),
                    ("nvidia", "NVIDIA API", self.settings.nvidia_api_key),
                ):
                    base = self.settings.nebius_base_url if kind == "nebius" else self.settings.nvidia_base_url
                    db.add(Provider(
                        name=name, kind=kind, base_url=base or KIND_DEFAULT_URLS[kind],
                        api_key_enc=self.vault.encrypt(key) if key else None,
                    ))
                db.commit()
            providers = {p.kind: p for p in db.exec(select(Provider)).all()}
            for sdef in SLOT_DEFS:
                if db.get(ModelSlot, sdef.slot) is None:
                    provider = providers.get(sdef.default_provider_kind)
                    db.add(ModelSlot(slot=sdef.slot, provider_id=provider.id if provider else None))
            db.commit()

    # ------------------------------------------------------------ live status
    def device_status(self) -> dict:
        return self.device.status(self.sim.enabled)

    def snapshot(self) -> list[dict]:
        return [self.device_status(), self.sim.patrol_msg(), self.sim.position_msg()]

    async def publish_status_if_changed(self, force: bool = False) -> None:
        status_msg = self.device_status()
        key = (status_msg["state"], status_msg["device_id"])
        if force or key != self._last_status_key:
            previous = self._last_status_key
            self._last_status_key = key
            await self.hub.broadcast(status_msg)
            if previous is not None and previous[0] != status_msg["state"]:
                labels = {"online": "Car is ACTIVE (phone connected).", "simulated": "Simulated car is active.",
                          "offline": "Car is NOT ACTIVE."}
                await self.hub.log(labels[status_msg["state"]], "info" if status_msg["state"] != "offline" else "warn")

    async def monitor(self) -> None:
        """Push device status whenever it changes (e.g. heartbeats stop)."""
        while True:
            if self.device.phone_online() and self.sim.enabled:
                await self.sim.shutdown("The real phone connected, so the simulated car was switched off.")
            await self.publish_status_if_changed()
            await asyncio.sleep(1.0)

    def start(self) -> None:
        self._monitor = asyncio.create_task(self.monitor())

    async def stop(self) -> None:
        if self._monitor:
            self._monitor.cancel()
            with suppress(asyncio.CancelledError):
                await self._monitor


# ---------------------------------------------------------------- dependencies
def get_state(request: Request) -> AppState:
    return request.app.state.rova


def _bearer(authorization: str | None) -> str | None:
    if authorization and authorization.lower().startswith("bearer "):
        return authorization[7:].strip()
    return None


def require_admin(
    authorization: str | None = Header(default=None),
    state: AppState = Depends(get_state),
) -> str:
    token = _bearer(authorization)
    if not state.sessions.valid(token):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Log in to the console first.")
    return token  # type: ignore[return-value]


def require_device(
    authorization: str | None = Header(default=None),
    state: AppState = Depends(get_state),
) -> None:
    if not token_matches(_bearer(authorization), state.settings.device_token):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid device token.")
