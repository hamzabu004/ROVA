"""Admin sessions, device token check, and API-key encryption at rest."""

from __future__ import annotations

import hmac
import secrets
import time
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken


class KeyVault:
    """Encrypts provider API keys before they reach SQLite."""

    def __init__(self, secret_key: str | None, data_dir: Path):
        if secret_key is None:
            key_file = data_dir / "secret.key"
            if key_file.exists():
                secret_key = key_file.read_text(encoding="utf-8").strip()
            else:
                secret_key = Fernet.generate_key().decode()
                key_file.write_text(secret_key, encoding="utf-8")
        self._fernet = Fernet(secret_key.encode())

    def encrypt(self, plain: str) -> str:
        return self._fernet.encrypt(plain.encode()).decode()

    def decrypt(self, token: str | None) -> str | None:
        if not token:
            return None
        try:
            return self._fernet.decrypt(token.encode()).decode()
        except InvalidToken:
            # Secret key changed since the key was saved: treat as missing.
            return None


def key_hint(plain: str | None) -> str | None:
    if not plain:
        return None
    return "••••" + plain[-4:] if len(plain) > 8 else "••••"


class SessionStore:
    """In-memory admin sessions. Restarting the backend logs everyone out."""

    def __init__(self, password: str, hours: float):
        self._password = password
        self._ttl = hours * 3600
        self._sessions: dict[str, float] = {}

    def login(self, password: str) -> str | None:
        if not hmac.compare_digest(password.encode(), self._password.encode()):
            return None
        token = secrets.token_urlsafe(32)
        self._sessions[token] = time.time() + self._ttl
        return token

    def valid(self, token: str | None) -> bool:
        if not token:
            return False
        expiry = self._sessions.get(token)
        if expiry is None:
            return False
        if expiry < time.time():
            self._sessions.pop(token, None)
            return False
        return True

    def logout(self, token: str) -> None:
        self._sessions.pop(token, None)


def token_matches(given: str | None, expected: str) -> bool:
    return bool(given) and hmac.compare_digest(given.encode(), expected.encode())
