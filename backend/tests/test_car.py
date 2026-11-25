from __future__ import annotations

import time

from .conftest import wait_for


def patrol(client) -> dict:
    return client.app.state.rova.sim.patrol_msg()


def enable_sim(client, **kw):
    body = {"enabled": True, "speed": 10.0, **kw}
    r = client.put("/api/v1/simulator", json=body)
    assert r.status_code == 200, r.text
    return r


def test_offline_command_is_refused(client):
    assert client.get("/api/v1/device/status").json()["state"] == "offline"
    r = client.post("/api/v1/commands", json={"type": "start_patrol", "room_ids": ["lab_1"]})
    assert r.status_code == 409 and r.json()["error"] == "device_offline"
    assert "not active" in r.json()["detail"]


def test_heartbeat_makes_car_active_then_times_out(client):
    bad = client.post("/api/v1/device/heartbeat", json={"device_id": "nord"}, headers={"Authorization": "Bearer x"})
    assert bad.status_code == 401
    ok = client.post("/api/v1/device/heartbeat", json={"device_id": "nord", "battery_v": 7.6},
                     headers={"Authorization": "Bearer device-token"})
    assert ok.status_code == 200
    status = client.get("/api/v1/device/status").json()
    assert status["state"] == "online" and status["battery_v"] == 7.6
    # Phone is active but its command channel is not built yet: honest 503.
    r = client.post("/api/v1/commands", json={"type": "stop"})
    assert r.status_code == 503 and r.json()["error"] == "not_ready"
    # The simulator cannot be switched on while the real phone is active.
    assert client.put("/api/v1/simulator", json={"enabled": True}).status_code == 409
    wait_for(lambda: client.get("/api/v1/device/status").json()["state"] == "offline", timeout=3)


def test_simulated_patrol_completes(client):
    enable_sim(client)
    assert client.get("/api/v1/device/status").json()["state"] == "simulated"
    r = client.post("/api/v1/commands", json={"type": "start_patrol", "room_ids": ["lab_3", "lab_1"]})
    assert r.status_code == 200 and r.json()["target"] == "simulated"
    # Rooms are visited in corridor order.
    assert [x["room_id"] for x in patrol(client)["rooms"]] == ["lab_1", "lab_3"]
    # Second start while running is refused.
    assert client.post("/api/v1/commands", json={"type": "start_patrol", "room_ids": ["lab_1"]}).status_code == 409
    wait_for(lambda: patrol(client)["state"] == "Completed")
    rooms = patrol(client)["rooms"]
    assert all(x["status"] == "done" and x["result"] and x["simulated"] for x in rooms)
    pos = client.app.state.rova.sim.position_msg()
    assert pos["x_m"] == 0.0


def test_unreadable_plate_goes_to_review(client):
    enable_sim(client, unreadable_room_id="lab_2")
    client.post("/api/v1/commands", json={"type": "start_patrol", "room_ids": ["lab_1", "lab_2"]})
    wait_for(lambda: patrol(client)["state"] == "Completed")
    status = {x["room_id"]: x["status"] for x in patrol(client)["rooms"]}
    assert status == {"lab_1": "done", "lab_2": "uncertain"}


def test_takeover_manual_drive_and_handback(client):
    enable_sim(client, speed=1.0)
    client.post("/api/v1/commands", json={"type": "start_patrol", "room_ids": ["lab_3"]})
    # Manual drive is refused while the car drives itself.
    assert client.post("/api/v1/commands", json={"type": "manual_drive", "direction": "forward"}).status_code == 409
    wait_for(lambda: client.app.state.rova.sim.x > 0.5)
    assert client.post("/api/v1/commands", json={"type": "takeover"}).status_code == 200
    assert patrol(client)["state"] == "ManualTakeover" and patrol(client)["control"] == "manual"
    x_paused = client.app.state.rova.sim.x
    time.sleep(0.4)
    assert abs(client.app.state.rova.sim.x - x_paused) < 1e-6  # patrol really paused
    client.post("/api/v1/commands", json={"type": "manual_drive", "direction": "forward"})
    assert client.app.state.rova.sim.x > x_paused
    assert client.post("/api/v1/commands", json={"type": "handback"}).status_code == 200
    assert patrol(client)["state"] == "MovingToDoor"
    assert client.post("/api/v1/commands", json={"type": "estop"}).status_code == 200
    assert patrol(client)["state"] == "Cancelled"


def test_return_home_while_idle(client):
    enable_sim(client)
    client.post("/api/v1/commands", json={"type": "manual_drive", "direction": "forward"})
    assert client.app.state.rova.sim.x > 0
    client.post("/api/v1/commands", json={"type": "return_home"})
    wait_for(lambda: patrol(client)["state"] == "Idle" and client.app.state.rova.sim.x == 0.0)


def test_console_websocket(client):
    enable_sim(client)
    with client.websocket_connect(f"/api/v1/ws/console?token={client.token}") as ws:
        first = [ws.receive_json() for _ in range(4)]
        assert [m["type"] for m in first] == ["device_status", "patrol_state", "car_position", "log_history"]
        assert first[0]["state"] == "simulated"
        client.post("/api/v1/commands", json={"type": "start_patrol", "room_ids": ["lab_1"]})
        seen = set()
        for _ in range(200):
            msg = ws.receive_json()
            if msg["type"] == "patrol_state":
                seen.add(msg["state"])
            if "Completed" in seen:
                break
        assert {"MovingToDoor", "ReadingPlate", "InspectingDoor", "ReturningHome", "Completed"} <= seen


def test_websocket_requires_login(client):
    from starlette.websockets import WebSocketDisconnect
    try:
        with client.websocket_connect("/api/v1/ws/console?token=nope") as ws:
            ws.receive_json()
        raise AssertionError("should have been rejected")
    except WebSocketDisconnect as exc:
        assert exc.code == 4401


def test_settings_shows_phone_url(client):
    info = client.get("/api/v1/settings").json()
    assert info["device_token"] == "device-token"
    assert all(u.startswith("http://") for u in info["phone_urls"])
