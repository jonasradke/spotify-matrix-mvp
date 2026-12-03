"""Web UI login: one password (scrypt hash), HMAC-signed session cookies, login rate limit.

The password is set over SSH with ``python -m matrixd passwd`` — never through the
web UI — so nobody on the network can claim an unconfigured panel.
Changing the password invalidates all existing sessions.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import tempfile
import time
from pathlib import Path

COOKIE = "matrix_session"
SESSION_DAYS = 30
_SCRYPT = dict(n=2**14, r=8, p=1, dklen=32)


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


class Auth:
    def __init__(self, path: Path, now=time.time):
        self.path = Path(path)
        self.now = now
        self._data = self._load()

    def _load(self) -> dict:
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except (FileNotFoundError, ValueError):
            return {}

    def reload(self) -> None:
        self._data = self._load()

    @property
    def configured(self) -> bool:
        return bool(self._data.get("hash"))

    def set_password(self, password: str) -> None:
        if len(password) < 8:
            raise ValueError("Das Passwort muss mindestens 8 Zeichen lang sein")
        salt = secrets.token_bytes(16)
        digest = hashlib.scrypt(password.encode(), salt=salt, **_SCRYPT)
        self._data = {
            "salt": _b64(salt),
            "hash": _b64(digest),
            "secret": _b64(secrets.token_bytes(32)),  # new secret = all sessions invalid
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".auth-", suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(self._data, f)
        os.replace(tmp, self.path)

    def check_password(self, password: str) -> bool:
        if not self.configured:
            return False
        digest = hashlib.scrypt(password.encode(), salt=_unb64(self._data["salt"]), **_SCRYPT)
        return hmac.compare_digest(digest, _unb64(self._data["hash"]))

    # --- sessions ------------------------------------------------------------

    def _sign(self, payload: bytes) -> str:
        return _b64(hmac.new(_unb64(self._data["secret"]), payload, hashlib.sha256).digest())

    def new_session(self) -> str:
        payload = json.dumps({"exp": int(self.now()) + SESSION_DAYS * 86400, "n": secrets.token_hex(4)}).encode()
        return f"{_b64(payload)}.{self._sign(payload)}"

    def valid_session(self, token: str | None) -> bool:
        if not token or not self.configured or "." not in token:
            return False
        body, sig = token.rsplit(".", 1)
        try:
            payload = _unb64(body)
            if not hmac.compare_digest(sig, self._sign(payload)):
                return False
            return json.loads(payload)["exp"] > self.now()
        except (ValueError, KeyError, TypeError):
            return False


class LoginLimiter:
    """After 5 failed logins from one address, each further try needs a growing wait."""

    def __init__(self, now=time.monotonic, free_tries: int = 5, max_wait: float = 300):
        self.now = now
        self.free_tries = free_tries
        self.max_wait = max_wait
        self._fails: dict[str, tuple[int, float]] = {}

    def wait_seconds(self, client: str) -> float:
        n, last = self._fails.get(client, (0, 0.0))
        if n < self.free_tries:
            return 0.0
        wait = min(self.max_wait, 2 ** (n - self.free_tries + 1))
        return max(0.0, last + wait - self.now())

    def failed(self, client: str) -> None:
        n, _ = self._fails.get(client, (0, 0.0))
        self._fails[client] = (n + 1, self.now())
        if len(self._fails) > 1000:  # bound memory
            self._fails.pop(next(iter(self._fails)))

    def succeeded(self, client: str) -> None:
        self._fails.pop(client, None)
