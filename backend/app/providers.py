"""Talking to OpenAI-compatible providers: connection tests, model lists and slot test prompts.

Nebius Token Factory, the NVIDIA API, Ollama, vLLM and LM Studio all expose the same
`/models`, `/chat/completions` and `/embeddings` routes, so one client covers them all.
"""

from __future__ import annotations

import base64
import struct
import time
import zlib
from dataclasses import dataclass, field
from urllib.parse import urlparse

import httpx

KIND_DEFAULT_URLS = {
    "nebius": "https://api.studio.nebius.com/v1",
    "nvidia": "https://integrate.api.nvidia.com/v1",
    "openai_compatible": "",
}

# Tests swap this for an httpx.MockTransport.
transport: httpx.AsyncBaseTransport | None = None


@dataclass
class CallResult:
    ok: bool
    message: str
    latency_ms: int | None = None
    data: dict = field(default_factory=dict)


def _client(timeout_s: float) -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=httpx.Timeout(timeout_s), transport=transport)


def _headers(api_key: str | None, extra: dict[str, str]) -> dict[str, str]:
    headers = {"Accept": "application/json", **extra}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    return headers


def _url(base_url: str, path: str) -> str:
    return base_url.rstrip("/") + path


def _host(base_url: str) -> str:
    parsed = urlparse(base_url)
    return parsed.netloc or base_url


def describe_error(exc: Exception, base_url: str, timeout_s: float) -> str:
    """Turn transport errors into messages an operator can act on."""
    host = _host(base_url)
    if isinstance(exc, (httpx.UnsupportedProtocol, httpx.InvalidURL)):
        return "Invalid URL: it must start with http:// or https:// (e.g. http://192.168.1.50:11434/v1)."
    if isinstance(exc, httpx.ProxyError):
        return f"A proxy between this PC and {host} blocked the request ({exc}). Check this PC's proxy settings (HTTPS_PROXY) or network rules."
    if isinstance(exc, httpx.ConnectTimeout):
        return f"Timed out connecting to {host} after {timeout_s:g} s: check the IP, port and that both machines are on the same network."
    if isinstance(exc, httpx.TimeoutException):
        return f"{host} accepted the connection but did not answer within {timeout_s:g} s."
    if isinstance(exc, httpx.ConnectError):
        text = str(exc).lower()
        if "name or service" in text or "getaddrinfo" in text or "nodename" in text or "resolve" in text:
            return f"Could not resolve host {host}: check the spelling of the URL and that this PC has internet access."
        if "refused" in text:
            return f"Connection refused at {host}: is the server running and listening on 0.0.0.0 (not 127.0.0.1)?"
        return (f"Nothing answered at {host}: check that the server is running, listens on 0.0.0.0 (not 127.0.0.1), "
                "and that its firewall allows this port.")
    return f"Request failed: {type(exc).__name__}: {exc}"


def describe_status(resp: httpx.Response) -> str:
    code = resp.status_code
    if code in (401, 403):
        return f"Authentication failed (HTTP {code}): check the API key."
    if code == 404:
        return "Endpoint not found (HTTP 404): the base URL usually ends in /v1."
    if code == 429:
        return "Rate limited (HTTP 429): wait a moment or check the account's quota."
    body = resp.text.strip().replace("\n", " ")
    return f"HTTP {code}: {body[:200] or resp.reason_phrase}"


async def list_models(base_url: str, api_key: str | None, headers: dict, timeout_s: float) -> CallResult:
    started = time.perf_counter()
    try:
        async with _client(timeout_s) as client:
            resp = await client.get(_url(base_url, "/models"), headers=_headers(api_key, headers))
    except Exception as exc:  # noqa: BLE001 - every failure becomes a readable message
        return CallResult(False, describe_error(exc, base_url, timeout_s))
    latency = int((time.perf_counter() - started) * 1000)
    if resp.status_code >= 400:
        return CallResult(False, describe_status(resp), latency)
    try:
        payload = resp.json()
        items = payload["data"] if isinstance(payload, dict) else payload
        ids = sorted({str(m["id"]) for m in items if isinstance(m, dict) and "id" in m})
    except Exception:  # noqa: BLE001
        return CallResult(False, "The server answered, but not with an OpenAI-style model list. Is this the right base URL?", latency)
    return CallResult(True, f"Connected: {len(ids)} model{'s' if len(ids) != 1 else ''} available.", latency, {"models": ids})


def _png_square(rgb: tuple[int, int, int], size: int = 64) -> bytes:
    """A solid-colour PNG, built without image libraries."""

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    row = b"\x00" + bytes(rgb) * size
    raw = row * size
    ihdr = struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


TEST_IMAGE_B64 = base64.b64encode(_png_square((220, 30, 30))).decode()


async def test_chat(
    base_url: str,
    api_key: str | None,
    headers: dict,
    model: str,
    *,
    temperature: float,
    max_tokens: int,
    timeout_s: float,
    with_image: bool,
) -> CallResult:
    if with_image:
        content: list | str = [
            {"type": "text", "text": "What colour is this square? Answer with one word."},
            {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{TEST_IMAGE_B64}"}},
        ]
        expected = "red"
    else:
        content = "Reply with the single word OK."
        expected = "ok"
    body = {
        "model": model,
        "messages": [{"role": "user", "content": content}],
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    started = time.perf_counter()
    try:
        async with _client(timeout_s) as client:
            resp = await client.post(_url(base_url, "/chat/completions"), headers=_headers(api_key, headers), json=body)
    except Exception as exc:  # noqa: BLE001
        return CallResult(False, describe_error(exc, base_url, timeout_s))
    latency = int((time.perf_counter() - started) * 1000)
    if resp.status_code >= 400:
        msg = describe_status(resp)
        if resp.status_code in (400, 422) and with_image:
            msg += " This model may not accept images."
        return CallResult(False, msg, latency)
    try:
        payload = resp.json()
        message = payload["choices"][0]["message"]
        reply = (message.get("content") or "").strip()
        usage = payload.get("usage") or {}
    except Exception:  # noqa: BLE001
        return CallResult(False, "The server answered, but not with an OpenAI-style chat completion.", latency)
    data = {
        "reply": reply,
        "tokens_in": usage.get("prompt_tokens"),
        "tokens_out": usage.get("completion_tokens"),
        "model": payload.get("model", model),
    }
    if not reply:
        if message.get("reasoning_content") or message.get("reasoning"):
            return CallResult(False, "The model only produced reasoning text within the token limit. Raise max tokens and test again.", latency, data)
        return CallResult(False, "The model returned an empty reply.", latency, data)
    matched = expected in reply.lower()
    note = "The model answered correctly." if matched else f"Working, but the reply did not contain \"{expected}\"; check the answer below."
    data["matched_expected"] = matched
    return CallResult(True, note, latency, data)


async def test_embedding(base_url: str, api_key: str | None, headers: dict, model: str, *, timeout_s: float) -> CallResult:
    started = time.perf_counter()
    try:
        async with _client(timeout_s) as client:
            resp = await client.post(
                _url(base_url, "/embeddings"),
                headers=_headers(api_key, headers),
                json={"model": model, "input": "Lab 3, door on the left"},
            )
    except Exception as exc:  # noqa: BLE001
        return CallResult(False, describe_error(exc, base_url, timeout_s))
    latency = int((time.perf_counter() - started) * 1000)
    if resp.status_code >= 400:
        return CallResult(False, describe_status(resp), latency)
    try:
        payload = resp.json()
        vector = payload["data"][0]["embedding"]
        usage = payload.get("usage") or {}
    except Exception:  # noqa: BLE001
        return CallResult(False, "The server answered, but not with an OpenAI-style embedding.", latency)
    return CallResult(
        True,
        f"Working: {len(vector)}-dimensional embedding.",
        latency,
        {"dimensions": len(vector), "tokens_in": usage.get("prompt_tokens")},
    )
