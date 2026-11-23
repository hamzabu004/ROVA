"""Runtime configuration, read from environment variables (and backend/.env if present)."""

from __future__ import annotations

import os
import secrets
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BACKEND_DIR / ".env")

VERSION = "0.1.0-mvp"


def _env(name: str, default: str | None = None) -> str | None:
    value = os.environ.get(name)
    return value if value not in (None, "") else default


def _persisted_secret(path: Path, nbytes: int = 32) -> str:
    """Return a secret stored in `path`, creating it on first run."""
    if path.exists():
        return path.read_text(encoding="utf-8").strip()
    path.parent.mkdir(parents=True, exist_ok=True)
    value = secrets.token_urlsafe(nbytes)
    path.write_text(value, encoding="utf-8")
    return value


@dataclass
class Settings:
    data_dir: Path
    admin_password: str
    admin_password_is_default: bool
    device_token: str
    secret_key: str | None  # Fernet key; None means "generate and persist in data_dir"
    cors_origins: list[str]
    heartbeat_timeout_s: float
    rooms_file: Path
    nebius_api_key: str | None
    nebius_base_url: str
    nvidia_api_key: str | None
    nvidia_base_url: str
    session_hours: float = 12.0
    extra: dict = field(default_factory=dict)


def load_settings() -> Settings:
    data_dir = Path(_env("ROVA_DATA_DIR", str(BACKEND_DIR / "data"))).resolve()
    data_dir.mkdir(parents=True, exist_ok=True)

    password = _env("ADMIN_PASSWORD")
    device_token = _env("DEVICE_TOKEN") or _persisted_secret(data_dir / "device_token.txt")

    origins = _env("CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000") or ""
    return Settings(
        data_dir=data_dir,
        admin_password=password or "rova-admin",
        admin_password_is_default=password is None,
        device_token=device_token,
        secret_key=_env("ROVA_SECRET_KEY"),
        cors_origins=[o.strip() for o in origins.split(",") if o.strip()],
        heartbeat_timeout_s=float(_env("HEARTBEAT_TIMEOUT_S", "5") or 5),
        rooms_file=Path(_env("ROOMS_FILE", str(BACKEND_DIR / "seed" / "rooms.json"))),
        nebius_api_key=_env("NEBIUS_API_KEY"),
        nebius_base_url=_env("NEBIUS_BASE_URL", "https://api.studio.nebius.com/v1") or "",
        nvidia_api_key=_env("NVIDIA_API_KEY"),
        nvidia_base_url=_env("NVIDIA_BASE_URL", "https://integrate.api.nvidia.com/v1") or "",
    )
