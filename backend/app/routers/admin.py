"""Providers (API keys, base URLs) and model slots. Keys never leave the backend in full."""

from __future__ import annotations

import json
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field, field_validator
from sqlmodel import select

from .. import providers as prov
from ..db import ModelSlot, Provider, iso, session, utcnow
from ..security import key_hint
from ..slots import SLOT_BY_ID, SLOT_DEFS
from ..state import AppState, get_state, require_admin

router = APIRouter(prefix="/admin", dependencies=[Depends(require_admin)])

Kind = Literal["nebius", "nvidia", "openai_compatible"]


# ---------------------------------------------------------------- providers
class ProviderIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    kind: Kind
    base_url: str = ""
    api_key: str | None = None  # None or "" on update = keep the stored key
    clear_api_key: bool = False
    timeout_s: float = Field(default=15.0, ge=1, le=120)
    headers: dict[str, str] = Field(default_factory=dict)
    enabled: bool = True

    @field_validator("base_url")
    @classmethod
    def _url(cls, v: str) -> str:
        v = v.strip()
        if v and not v.startswith(("http://", "https://")):
            raise ValueError("Base URL must start with http:// or https://")
        return v.rstrip("/")

    @field_validator("headers")
    @classmethod
    def _no_auth_header(cls, v: dict[str, str]) -> dict[str, str]:
        if any(k.lower() == "authorization" for k in v):
            raise ValueError("Put the key in the API key field, not in an Authorization header.")
        return v


def provider_out(p: Provider, state: AppState) -> dict:
    plain = state.vault.decrypt(p.api_key_enc)
    with session(state.engine) as db:
        used_by = [s.slot for s in db.exec(select(ModelSlot).where(ModelSlot.provider_id == p.id)).all()]
    return {
        "id": p.id,
        "name": p.name,
        "kind": p.kind,
        "base_url": p.base_url,
        "has_api_key": plain is not None,
        "api_key_hint": key_hint(plain),
        "api_key_unreadable": p.api_key_enc is not None and plain is None,
        "timeout_s": p.timeout_s,
        "headers": json.loads(p.headers_json or "{}"),
        "enabled": p.enabled,
        "used_by_slots": used_by,
        "last_test": {
            "ok": p.last_test_ok,
            "at": iso(p.last_test_at),
            "message": p.last_test_msg,
            "latency_ms": p.last_latency_ms,
        },
    }


def _get_provider(db, provider_id: int) -> Provider:
    p = db.get(Provider, provider_id)
    if p is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Provider not found.")
    return p


def _apply(p: Provider, body: ProviderIn, state: AppState) -> None:
    base_url = body.base_url or prov.KIND_DEFAULT_URLS[body.kind]
    if not base_url:
        raise HTTPException(422, "A base URL is needed for a private or local server, e.g. http://192.168.1.50:11434/v1")
    p.name, p.kind, p.base_url = body.name.strip(), body.kind, base_url
    p.timeout_s, p.enabled = body.timeout_s, body.enabled
    p.headers_json = json.dumps(body.headers)
    if body.clear_api_key:
        p.api_key_enc = None
    elif body.api_key:
        p.api_key_enc = state.vault.encrypt(body.api_key.strip())


def _name_taken(db, name: str, exclude_id: int | None = None) -> bool:
    existing = db.exec(select(Provider).where(Provider.name == name.strip())).first()
    return existing is not None and existing.id != exclude_id


@router.get("/providers")
def list_providers(state: AppState = Depends(get_state)) -> dict:
    with session(state.engine) as db:
        rows = db.exec(select(Provider).order_by(Provider.id)).all()
    return {"providers": [provider_out(p, state) for p in rows], "kind_default_urls": prov.KIND_DEFAULT_URLS}


@router.post("/providers", status_code=201)
async def create_provider(body: ProviderIn, state: AppState = Depends(get_state)) -> dict:
    with session(state.engine) as db:
        if _name_taken(db, body.name):
            raise HTTPException(status.HTTP_409_CONFLICT, f"A provider named {body.name!r} already exists.")
        p = Provider(name=body.name, kind=body.kind, base_url="")
        _apply(p, body, state)
        db.add(p)
        db.commit()
        db.refresh(p)
    await state.hub.log(f"Provider {p.name!r} added ({p.base_url}).", source="admin")
    return provider_out(p, state)


@router.put("/providers/{provider_id}")
async def update_provider(provider_id: int, body: ProviderIn, state: AppState = Depends(get_state)) -> dict:
    with session(state.engine) as db:
        p = _get_provider(db, provider_id)
        if _name_taken(db, body.name, exclude_id=provider_id):
            raise HTTPException(status.HTTP_409_CONFLICT, f"A provider named {body.name!r} already exists.")
        if not body.enabled:
            used = db.exec(select(ModelSlot).where(ModelSlot.provider_id == provider_id)).all()
            if used:
                raise HTTPException(status.HTTP_409_CONFLICT, "Cannot disable: used by " + ", ".join(s.slot for s in used))
        _apply(p, body, state)
        p.last_test_ok = None  # settings changed, so the old test result no longer applies
        db.add(p)
        db.commit()
        db.refresh(p)
    await state.hub.log(f"Provider {p.name!r} updated.", source="admin")
    return provider_out(p, state)


@router.delete("/providers/{provider_id}")
async def delete_provider(provider_id: int, state: AppState = Depends(get_state)) -> dict:
    with session(state.engine) as db:
        p = _get_provider(db, provider_id)
        used = db.exec(select(ModelSlot).where(ModelSlot.provider_id == provider_id)).all()
        if used:
            raise HTTPException(status.HTTP_409_CONFLICT, "Cannot delete: used by " + ", ".join(s.slot for s in used) + ". Change those slots first.")
        name = p.name
        db.delete(p)
        db.commit()
    await state.hub.log(f"Provider {name!r} deleted.", "warn", "admin")
    return {"ok": True}


def _credentials(p: Provider, state: AppState) -> tuple[str | None, dict]:
    return state.vault.decrypt(p.api_key_enc), json.loads(p.headers_json or "{}")


@router.post("/providers/{provider_id}/test")
async def test_provider(provider_id: int, state: AppState = Depends(get_state)) -> dict:
    with session(state.engine) as db:
        p = _get_provider(db, provider_id)
    key, headers = _credentials(p, state)
    result = await prov.list_models(p.base_url, key, headers, p.timeout_s)
    if not result.ok and not key and "Authentication" in result.message:
        result.message += " No API key is saved for this provider."
    with session(state.engine) as db:
        p = _get_provider(db, provider_id)
        p.last_test_ok, p.last_test_at = result.ok, utcnow()
        p.last_test_msg, p.last_latency_ms = result.message, result.latency_ms
        db.add(p)
        db.commit()
    await state.hub.log(f"Provider test {p.name!r}: {result.message}", "info" if result.ok else "warn", "admin")
    return {"ok": result.ok, "message": result.message, "latency_ms": result.latency_ms,
            "model_count": len(result.data.get("models", [])), "models": result.data.get("models", [])}


@router.get("/providers/{provider_id}/models")
async def provider_models(provider_id: int, state: AppState = Depends(get_state)) -> dict:
    with session(state.engine) as db:
        p = _get_provider(db, provider_id)
    key, headers = _credentials(p, state)
    result = await prov.list_models(p.base_url, key, headers, p.timeout_s)
    if not result.ok:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, result.message)
    return {"models": result.data["models"], "latency_ms": result.latency_ms}


# ---------------------------------------------------------------- model slots
class SlotIn(BaseModel):
    provider_id: int | None
    model_id: str = Field(default="", max_length=200)
    temperature: float = Field(default=0.0, ge=0, le=2)
    max_tokens: int = Field(default=256, ge=1, le=8192)
    timeout_s: float = Field(default=10.0, ge=1, le=120)


def slot_out(row: ModelSlot, providers_by_id: dict[int, Provider]) -> dict:
    sdef = SLOT_BY_ID[row.slot]
    p = providers_by_id.get(row.provider_id) if row.provider_id else None
    return {
        "slot": row.slot,
        "label": sdef.label,
        "description": sdef.description,
        "endpoint": sdef.endpoint,
        "needs_image": sdef.needs_image,
        "suggested_model": sdef.suggested_model,
        "provider_id": row.provider_id,
        "provider_name": p.name if p else None,
        "model_id": row.model_id,
        "temperature": row.temperature,
        "max_tokens": row.max_tokens,
        "timeout_s": row.timeout_s,
        "updated_at": iso(row.updated_at),
        "ready": bool(p and p.enabled and row.model_id),
    }


@router.get("/model-slots")
def list_slots(state: AppState = Depends(get_state)) -> dict:
    with session(state.engine) as db:
        providers_by_id = {p.id: p for p in db.exec(select(Provider)).all()}
        rows = {r.slot: r for r in db.exec(select(ModelSlot)).all()}
    return {"slots": [slot_out(rows[s.slot], providers_by_id) for s in SLOT_DEFS if s.slot in rows]}


@router.put("/model-slots/{slot}")
async def update_slot(slot: str, body: SlotIn, state: AppState = Depends(get_state)) -> dict:
    if slot not in SLOT_BY_ID:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown slot.")
    with session(state.engine) as db:
        if body.provider_id is not None:
            p = db.get(Provider, body.provider_id)
            if p is None:
                raise HTTPException(422, "That provider does not exist.")
            if not p.enabled:
                raise HTTPException(422, "That provider is disabled.")
        row = db.get(ModelSlot, slot) or ModelSlot(slot=slot)
        row.provider_id, row.model_id = body.provider_id, body.model_id.strip()
        row.temperature, row.max_tokens, row.timeout_s = body.temperature, body.max_tokens, body.timeout_s
        row.updated_at = utcnow()
        db.add(row)
        db.commit()
        db.refresh(row)
        providers_by_id = {p.id: p for p in db.exec(select(Provider)).all()}
    out = slot_out(row, providers_by_id)
    await state.hub.log(f"Model for {out['label']}: {out['model_id'] or '(none)'} @ {out['provider_name'] or '(no provider)'}.", source="admin")
    return out


@router.post("/model-slots/{slot}/test")
async def test_slot(slot: str, state: AppState = Depends(get_state)) -> dict:
    sdef = SLOT_BY_ID.get(slot)
    if sdef is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown slot.")
    with session(state.engine) as db:
        row = db.get(ModelSlot, slot)
        p = db.get(Provider, row.provider_id) if row and row.provider_id else None
    if row is None or p is None:
        raise HTTPException(422, "Choose a provider for this slot first.")
    if not row.model_id:
        raise HTTPException(422, "Choose or type a model for this slot first.")
    key, headers = _credentials(p, state)
    if sdef.endpoint == "embeddings":
        result = await prov.test_embedding(p.base_url, key, headers, row.model_id, timeout_s=row.timeout_s)
    else:
        result = await prov.test_chat(
            p.base_url, key, headers, row.model_id,
            temperature=row.temperature, max_tokens=row.max_tokens,
            timeout_s=row.timeout_s, with_image=sdef.needs_image,
        )
    await state.hub.log(f"Slot test {sdef.label} ({row.model_id}): {result.message}", "info" if result.ok else "warn", "admin")
    return {"ok": result.ok, "message": result.message, "latency_ms": result.latency_ms,
            "sent_image": sdef.needs_image and sdef.endpoint == "chat", **result.data}
