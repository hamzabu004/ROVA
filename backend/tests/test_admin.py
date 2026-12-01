from __future__ import annotations

import sqlite3

from .conftest import GOOD_KEY


def make_provider(client, **overrides):
    body = {"name": "Lab PC", "kind": "openai_compatible", "base_url": "http://fake.local/v1/", "api_key": GOOD_KEY}
    body.update(overrides)
    return client.post("/api/v1/admin/providers", json=body)


def test_login_required(client):
    anon = client.get("/api/v1/admin/providers", headers={"Authorization": ""})
    assert anon.status_code == 401
    assert client.post("/api/v1/auth/login", json={"password": "nope"}).status_code == 401


def test_seeded_providers_and_slots(client):
    providers = client.get("/api/v1/admin/providers").json()["providers"]
    assert {p["kind"] for p in providers} == {"nebius", "nvidia"}
    slots = client.get("/api/v1/admin/model-slots").json()["slots"]
    assert [s["slot"] for s in slots][:2] == ["plate_reader", "doorway_inspector"]
    by_slot = {s["slot"]: s for s in slots}
    assert by_slot["comparison_vlm"]["provider_name"] == "NVIDIA API"
    assert not by_slot["plate_reader"]["ready"]  # no model chosen yet


def test_key_is_masked_and_encrypted(client, settings):
    out = make_provider(client).json()
    assert out["base_url"] == "http://fake.local/v1"
    assert out["has_api_key"] and out["api_key_hint"] == "••••abcd"
    assert GOOD_KEY not in str(client.get("/api/v1/admin/providers").json())
    raw = sqlite3.connect(settings.data_dir / "rova.db").execute("select api_key_enc from provider where name='Lab PC'").fetchone()[0]
    assert GOOD_KEY not in raw

    # Updating without a key keeps it; clear_api_key removes it.
    pid = out["id"]
    kept = client.put(f"/api/v1/admin/providers/{pid}", json={"name": "Lab PC", "kind": "openai_compatible",
                                                            "base_url": "http://fake.local/v1", "api_key": ""}).json()
    assert kept["has_api_key"]
    cleared = client.put(f"/api/v1/admin/providers/{pid}", json={"name": "Lab PC", "kind": "openai_compatible",
                                                               "base_url": "http://fake.local/v1", "clear_api_key": True}).json()
    assert not cleared["has_api_key"]


def test_validation(client):
    assert make_provider(client, base_url="192.168.1.5:11434").status_code == 422
    assert make_provider(client, base_url="").status_code == 422  # private server needs a URL
    assert make_provider(client, headers={"Authorization": "x"}).status_code == 422
    assert make_provider(client).status_code == 201
    assert make_provider(client).status_code == 409  # duplicate name


def test_connection_tests(client):
    pid = make_provider(client).json()["id"]
    ok = client.post(f"/api/v1/admin/providers/{pid}/test").json()
    assert ok["ok"] and ok["model_count"] == 3 and "vision-model" in ok["models"]

    bad = make_provider(client, name="Bad key", api_key="wrong").json()["id"]
    res = client.post(f"/api/v1/admin/providers/{bad}/test").json()
    assert not res["ok"] and "Authentication failed" in res["message"]

    dead = make_provider(client, name="Off", base_url="http://10.9.9.9:11434/v1").json()["id"]
    res = client.post(f"/api/v1/admin/providers/{dead}/test").json()
    assert not res["ok"] and "Connection refused at 10.9.9.9:11434" in res["message"]

    listed = client.get(f"/api/v1/admin/providers/{pid}/models").json()
    assert listed["models"] == ["embed-model", "text-model", "vision-model"]
    stored = next(p for p in client.get("/api/v1/admin/providers").json()["providers"] if p["id"] == dead)
    assert stored["last_test"]["ok"] is False


def test_slot_change_and_test(client):
    pid = make_provider(client).json()["id"]
    r = client.post("/api/v1/admin/model-slots/doorway_inspector/test")
    assert r.status_code == 422  # no model chosen yet

    slot = client.put("/api/v1/admin/model-slots/doorway_inspector",
                      json={"provider_id": pid, "model_id": "vision-model", "max_tokens": 32}).json()
    assert slot["ready"] and slot["provider_name"] == "Lab PC"
    res = client.post("/api/v1/admin/model-slots/doorway_inspector/test").json()
    assert res["ok"] and res["sent_image"] and res["reply"] == "Red" and res["matched_expected"]

    client.put("/api/v1/admin/model-slots/doorway_inspector", json={"provider_id": pid, "model_id": "text-model"})
    res = client.post("/api/v1/admin/model-slots/doorway_inspector/test").json()
    assert not res["ok"] and "may not accept images" in res["message"]

    client.put("/api/v1/admin/model-slots/summary_writer", json={"provider_id": pid, "model_id": "thinker"})
    res = client.post("/api/v1/admin/model-slots/summary_writer/test").json()
    assert not res["ok"] and "Raise max tokens" in res["message"]

    client.put("/api/v1/admin/model-slots/embedding", json={"provider_id": pid, "model_id": "embed-model"})
    res = client.post("/api/v1/admin/model-slots/embedding/test").json()
    assert res["ok"] and res["dimensions"] == 1024


def test_provider_in_use_cannot_be_deleted(client):
    pid = make_provider(client).json()["id"]
    client.put("/api/v1/admin/model-slots/plate_reader", json={"provider_id": pid, "model_id": "vision-model"})
    assert client.delete(f"/api/v1/admin/providers/{pid}").status_code == 409
    client.put("/api/v1/admin/model-slots/plate_reader", json={"provider_id": None, "model_id": ""})
    assert client.delete(f"/api/v1/admin/providers/{pid}").status_code == 200
