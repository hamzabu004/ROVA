from __future__ import annotations

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

router = APIRouter()


@router.websocket("/ws/console")
async def console_ws(ws: WebSocket, token: str | None = None):
    """Live events for the console: device_status, patrol_state, car_position, log."""
    state = ws.app.state.rova
    if not state.sessions.valid(token):
        await ws.close(code=4401, reason="Log in first")
        return
    await state.hub.connect(ws)
    try:
        while True:
            # The console only listens; incoming text is a keep-alive ping.
            if await ws.receive_text() == "ping":
                await ws.send_text('{"type":"pong"}')
    except WebSocketDisconnect:
        pass
    finally:
        await state.hub.disconnect(ws)
