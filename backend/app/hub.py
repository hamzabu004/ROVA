"""Fan-out of live events to every open console WebSocket."""

from __future__ import annotations

import asyncio
import json
from collections import deque
from typing import Any, Callable

from fastapi import WebSocket

from .db import iso, utcnow


class ConsoleHub:
    def __init__(self, log_size: int = 100):
        self._clients: set[WebSocket] = set()
        self._lock = asyncio.Lock()
        self.logs: deque[dict] = deque(maxlen=log_size)
        self.snapshot: Callable[[], list[dict]] = lambda: []

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        async with self._lock:
            self._clients.add(ws)
        for msg in self.snapshot():
            await ws.send_text(json.dumps(msg))
        await ws.send_text(json.dumps({"type": "log_history", "entries": list(self.logs)}))

    async def disconnect(self, ws: WebSocket) -> None:
        async with self._lock:
            self._clients.discard(ws)

    async def broadcast(self, msg: dict[str, Any]) -> None:
        text = json.dumps(msg)
        async with self._lock:
            clients = list(self._clients)
        dead = []
        for ws in clients:
            try:
                await ws.send_text(text)
            except Exception:  # noqa: BLE001 - a closed socket must not stop the others
                dead.append(ws)
        if dead:
            async with self._lock:
                for ws in dead:
                    self._clients.discard(ws)

    async def log(self, message: str, level: str = "info", source: str = "backend") -> None:
        entry = {"at": iso(utcnow()), "level": level, "source": source, "message": message}
        self.logs.append(entry)
        await self.broadcast({"type": "log", **entry})
