"""Keys and logins entered in the web UI (Spotify app, MQTT), kept apart from settings.

Stored in ``secrets.json`` with mode 0600. The web UI never gets the secret values
back, only whether they are set. Values from an old ``.env`` are imported once.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
import threading
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from typing import Callable

from .envfile import load_env

SECRET_FIELDS = ("spotify_client_secret", "mqtt_password")
_HOST = re.compile(r"^[A-Za-z0-9.\-:\[\]]{1,253}$")
_CLIENT_ID = re.compile(r"^[A-Za-z0-9]{16,64}$")


@dataclass
class Secrets:
    spotify_client_id: str = ""
    spotify_client_secret: str = ""
    spotify_redirect_uri: str = ""  # empty = https://<hostname>.local/callback
    mqtt_enabled: bool = False
    mqtt_host: str = ""
    mqtt_port: int = 1883
    mqtt_user: str = ""
    mqtt_password: str = ""

    def public(self) -> dict:
        """What the web UI may see: secrets only as 'is set'."""
        d = asdict(self)
        for name in SECRET_FIELDS:
            d[name] = bool(d[name])
        return d


def validate(patch: dict) -> dict:
    """Check a patch from the web UI; raises ValueError with a German message."""
    known = {f.name for f in fields(Secrets)}
    out: dict = {}
    for key, value in patch.items():
        if key not in known:
            raise ValueError(f"Unbekanntes Feld: {key}")
        if key == "mqtt_enabled":
            out[key] = bool(value)
        elif key == "mqtt_port":
            try:
                port = int(value)
            except (TypeError, ValueError):
                raise ValueError("Port muss eine Zahl sein") from None
            if not 1 <= port <= 65535:
                raise ValueError("Port muss zwischen 1 und 65535 liegen")
            out[key] = port
        else:
            if not isinstance(value, str):
                raise ValueError(f"{key}: Text erwartet")
            value = value.strip()
            if len(value) > 500 or any(c in value for c in "\r\n\0"):
                raise ValueError(f"{key}: ungültiger Wert")
            if key == "spotify_client_id" and value and not _CLIENT_ID.match(value):
                raise ValueError("Die Client-ID besteht aus 32 Buchstaben und Zahlen")
            if key == "spotify_client_secret" and value and not _CLIENT_ID.match(value):
                raise ValueError("Das Client-Secret besteht aus 32 Buchstaben und Zahlen")
            if key == "mqtt_host" and value and not _HOST.match(value):
                raise ValueError("Ungültiger Servername")
            if key == "spotify_redirect_uri" and value and not value.startswith(("https://", "http://127.0.0.1")):
                raise ValueError("Die Weiterleitungs-Adresse muss mit https:// beginnen")
            out[key] = value
    return out


class SecretStore:
    def __init__(self, path: Path, env_file: Path | None = None):
        self.path = Path(path)
        self._lock = threading.Lock()
        self._listeners: list[Callable[[Secrets, Secrets], None]] = []
        self._secrets = self._load()
        if env_file is not None:
            self._import_env(Path(env_file))

    def _load(self) -> Secrets:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (FileNotFoundError, ValueError):
            return Secrets()
        known = {f.name for f in fields(Secrets)}
        try:
            return Secrets(**{k: v for k, v in data.items() if k in known})
        except TypeError:
            return Secrets()

    def _import_env(self, env_file: Path) -> None:
        """Take Spotify/MQTT values from an old .env once, if not set here yet."""
        env = load_env(env_file, override=False) if env_file.exists() else {}
        pick = lambda *names: next((env[n].strip() for n in names if env.get(n, "").strip()), "")  # noqa: E731
        patch = {}
        cid = pick("SPOTIFY_CLIENT_ID", "SPOTIPY_CLIENT_ID")
        secret = pick("SPOTIFY_CLIENT_SECRET", "SPOTIPY_CLIENT_SECRET")
        if cid and not self._secrets.spotify_client_id and _CLIENT_ID.match(cid):
            patch["spotify_client_id"] = cid
        if secret and not self._secrets.spotify_client_secret and _CLIENT_ID.match(secret):
            patch["spotify_client_secret"] = secret
        uri = pick("SPOTIFY_REDIRECT_URI", "SPOTIPY_REDIRECT_URI")
        if uri and not self._secrets.spotify_redirect_uri:
            patch["spotify_redirect_uri"] = uri
        if patch:
            self.update(patch)

    @property
    def current(self) -> Secrets:
        return self._secrets

    def on_change(self, callback: Callable[[Secrets, Secrets], None]) -> None:
        self._listeners.append(callback)

    def update(self, patch: dict) -> Secrets:
        clean = validate(patch)
        with self._lock:
            new = Secrets(**{**asdict(self._secrets), **clean})
            self._write(new)
            old, self._secrets = self._secrets, new
        for cb in self._listeners:
            cb(old, new)
        return new

    def _write(self, secrets: Secrets) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".secrets-", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(asdict(secrets), f, indent=2)
            os.chmod(tmp, 0o600)
            os.replace(tmp, self.path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
