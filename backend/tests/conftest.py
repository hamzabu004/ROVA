from __future__ import annotations

import json
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from app import providers as prov
from app.config import BACKEND_DIR, Settings
from app.main import create_app

GOOD_KEY = "sk-test-1234567890abcd"


def fake_provider(request: httpx.Request) -> httpx.Response:
    """A tiny OpenAI-compatible server at http://fake.local/v1 and a dead host at 10.9.9.9."""
    if request.url.host != "fake.local":
        raise httpx.ConnectError("[Errno 111] Connection refused", request=request)
    if request.headers.get("authorization") != f"Bearer {GOOD_KEY}":
        return httpx.Response(401, json={"error": "bad key"})
    path = request.url.path
    if path == "/v1/models":
        return httpx.Response(200, json={"data": [{"id": "vision-model"}, {"id": "text-model"}, {"id": "embed-model"}]})
    if path == "/v1/chat/completions":
        body = json.loads(request.content)
        content = body["messages"][0]["content"]
        has_image = isinstance(content, list)
        if body["model"] == "text-model" and has_image:
            return httpx.Response(400, json={"error": "image input not supported"})
        if body["model"] == "thinker":
            return httpx.Response(200, json={"choices": [{"message": {"content": "", "reasoning_content": "hmm"}}]})
        reply = "Red" if has_image else "OK"
        return httpx.Response(200, json={"model": body["model"], "choices": [{"message": {"content": reply}}],
                                         "usage": {"prompt_tokens": 12, "completion_tokens": 1}})
    if path == "/v1/embeddings":
        return httpx.Response(200, json={"data": [{"embedding": [0.1] * 1024}], "usage": {"prompt_tokens": 6}})
    return httpx.Response(404)


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(
        data_dir=tmp_path,
        admin_password="pw",
        admin_password_is_default=False,
        device_token="device-token",
        secret_key=None,
        cors_origins=["http://localhost:3000"],
        heartbeat_timeout_s=1.0,
        rooms_file=BACKEND_DIR / "seed" / "rooms.json",
        nebius_api_key=None,
        nebius_base_url="https://api.studio.nebius.com/v1",
        nvidia_api_key=None,
        nvidia_base_url="https://integrate.api.nvidia.com/v1",
    )


@pytest.fixture
def client(settings):
    prov.transport = httpx.MockTransport(fake_provider)
    app = create_app(settings)
    with TestClient(app) as c:
        token = c.post("/api/v1/auth/login", json={"password": "pw"}).json()["token"]
        c.headers.update({"Authorization": f"Bearer {token}"})
        c.token = token  # type: ignore[attr-defined]
        yield c
    prov.transport = None


def wait_for(predicate, timeout: float = 8.0, interval: float = 0.05):
    deadline = time.time() + timeout
    while time.time() < deadline:
        value = predicate()
        if value:
            return value
        time.sleep(interval)
    raise AssertionError("condition not met in time")
