"""ROVA MVP backend: console API, provider admin, device status and the simulated car."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import VERSION, Settings, load_settings
from .routers import admin, commands, device, public, ws
from .state import AppState

log = logging.getLogger("rova")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        state = AppState(settings)
        app.state.rova = state
        if settings.admin_password_is_default:
            log.warning("ADMIN_PASSWORD is not set; using the default 'rova-admin'. Set it in backend/.env.")
        state.start()
        await state.hub.log("Backend started.")
        yield
        await state.sim.configure(enabled=False, speed=1.0, unreadable_room_id=None)
        await state.stop()

    app = FastAPI(title="ROVA backend (MVP)", version=VERSION, lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        # The console opened from another device on the LAN (e.g. http://192.168.43.20:3000).
        allow_origin_regex=r"https?://(localhost|127\.0\.0\.1|10\.\d+\.\d+\.\d+|192\.168\.\d+\.\d+|172\.(1[6-9]|2\d|3[01])\.\d+\.\d+):3000",
        allow_methods=["GET", "POST", "PUT", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
    )
    for module in (public, device, commands, admin, ws):
        app.include_router(module.router, prefix="/api/v1")
    return app


app = create_app()
