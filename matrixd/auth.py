"""Web UI login: one password (scrypt hash), HMAC-signed session cookies, login rate limit.

First setup: while no password exists, the panel itself shows a 6-digit pairing
code. Only someone who can see the panel can enter it in the web UI and choose the
password, so nobody else on the network can claim a new panel. The code changes
after 5 wrong tries. ``python -m matrixd passwd`` (SSH) still works as a fallback.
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
        self._save()

    def revoke_sessions(self) -> None:
        """Sign out every device: a new signing secret makes all session cookies invalid."""
        if self.configured:
            self._data["secret"] = _b64(secrets.token_bytes(32))
            self._save()

    def _save(self) -> None:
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


class Pairing:
    """The one-time code shown on the panel until a password is set."""

    MAX_TRIES = 5

    def __init__(self):
        self.code = self._new()
        self._tries = 0

    @staticmethod
    def _new() -> str:
        return f"{secrets.randbelow(1_000_000):06d}"

    def check(self, code: str) -> bool:
        ok = hmac.compare_digest(str(code).strip().replace(" ", ""), self.code)
        if ok:
            self.code, self._tries = self._new(), 0  # single use
        else:
            self._tries += 1
            if self._tries >= self.MAX_TRIES:
                self.code, self._tries = self._new(), 0
        return ok
