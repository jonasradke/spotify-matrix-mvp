"""Spotify Web API: OAuth (authorization code), token storage and adaptive polling.

Polling strategy (instead of the MVP's fixed 1 s):
  playing  -> every POLL_PLAYING s, or just after the current track should end
  paused / nothing, music within the last ACTIVE_WINDOW s -> every POLL_PAUSED s
  nothing for longer -> every POLL_IDLE s
So a pause, a resume or a new song shows within about two seconds.
  errors   -> exponential backoff up to POLL_MAX_BACKOFF s; 429 honours Retry-After
Progress between polls is interpolated locally (Playback.progress_at), so the
progress bar moves smoothly without extra requests.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import logging
import os
import secrets
import tempfile
import time
from pathlib import Path
from typing import Callable
from urllib.parse import urlencode

import httpx

from ..state import AppState, Playback
from .art import ArtCache

log = logging.getLogger(__name__)

AUTH_URL = "https://accounts.spotify.com/authorize"
TOKEN_URL = "https://accounts.spotify.com/api/token"
API = "https://api.spotify.com/v1"
# user-read-private: the account's plan (Premium is needed for the playback buttons)
SCOPES = "user-read-currently-playing user-read-playback-state user-modify-playback-state user-read-private"

POLL_PLAYING = 2.0
POLL_PAUSED = 2.0
POLL_IDLE = 5.0
ACTIVE_WINDOW = 15 * 60.0
POLL_MAX_BACKOFF = 120.0
TRACK_END_MARGIN = 0.6
REQUEST_ARRIVAL_S = 0.025  # how long a request takes to reach Spotify (half a typical round trip)


class SpotifyAuthError(Exception):
    """The refresh token is no longer valid: the user has to link Spotify again."""


class TokenStore:
    def __init__(self, path: Path):
        self.path = Path(path)

    def load(self) -> dict | None:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return data if data.get("refresh_token") else None
        except (FileNotFoundError, ValueError):
            return None

    def save(self, token: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".token-", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(token, f)
            os.chmod(tmp, 0o600)
            os.replace(tmp, self.path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    def clear(self) -> None:
        try:
            self.path.unlink()
        except FileNotFoundError:
            pass


class SpotifyClient:
    def __init__(
        self,
        client_id: str,
        client_secret: str,
        redirect_uri: str,
        tokens: TokenStore,
        http: httpx.AsyncClient,
        now: Callable[[], float] = time.time,
    ):
        self.client_id = client_id
        self.client_secret = client_secret
        self.redirect_uri = redirect_uri
        self.tokens = tokens
        self.http = http
        self.now = now
        self._token = tokens.load()
        self._pending_states: dict[str, float] = {}
        self._refresh_lock = asyncio.Lock()
        self._profile: dict | None = None

    @property
    def configured(self) -> bool:
        return bool(self.client_id)

    @property
    def pkce(self) -> bool:
        """Without a client secret the login uses PKCE (a one-time key per login instead)."""
        return not self.client_secret

    @property
    def linked(self) -> bool:
        return self._token is not None

    # --- OAuth -------------------------------------------------------------

    def authorize_url(self) -> str:
        state = secrets.token_urlsafe(16)
        cutoff = self.now() - 600
        self._pending_states = {s: v for s, v in self._pending_states.items() if v[0] > cutoff}
        verifier = secrets.token_urlsafe(64)
        self._pending_states[state] = (self.now(), verifier)
        params = {
            "client_id": self.client_id,
            "response_type": "code",
            "redirect_uri": self.redirect_uri,
            "scope": SCOPES,
            "state": state,
        }
        if self.pkce:
            digest = hashlib.sha256(verifier.encode()).digest()
            params["code_challenge"] = base64.urlsafe_b64encode(digest).rstrip(b"=").decode()
            params["code_challenge_method"] = "S256"
        return AUTH_URL + "?" + urlencode(params)

    def _basic_auth(self) -> dict:
        if self.pkce:
            return {}
        raw = f"{self.client_id}:{self.client_secret}".encode()
        return {"Authorization": "Basic " + base64.b64encode(raw).decode()}

    def _client(self) -> dict:
        """With PKCE the app is named in the form instead of a Basic-Auth header."""
        return {"client_id": self.client_id} if self.pkce else {}

    async def finish_login(self, code: str, state: str) -> None:
        pending = self._pending_states.pop(state, None) if state else None
        if pending is None:
            raise SpotifyAuthError("Ungültiger oder abgelaufener Login-Versuch")
        extra = {**self._client(), "code_verifier": pending[1]} if self.pkce else {}
        r = await self.http.post(TOKEN_URL, headers=self._basic_auth(), data={
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": self.redirect_uri,
            **extra,
        })
        if r.status_code != 200:
            raise SpotifyAuthError(f"Token-Austausch fehlgeschlagen ({r.status_code})")
        self._store(r.json())
        self._profile = None

    def logout(self) -> None:
        self._token = None
        self._profile = None
        self.tokens.clear()

    def _store(self, data: dict) -> None:
        token = {
            "access_token": data["access_token"],
            "refresh_token": data.get("refresh_token") or (self._token or {}).get("refresh_token"),
            "expires_at": self.now() + int(data.get("expires_in", 3600)),
        }
        self._token = token
        self.tokens.save(token)

    async def _access_token(self, force_refresh: bool = False) -> str:
        if not self._token:
            raise SpotifyAuthError("Spotify ist nicht verbunden")
        async with self._refresh_lock:
            if force_refresh or self._token["expires_at"] - self.now() < 60:
                r = await self.http.post(TOKEN_URL, headers=self._basic_auth(), data={
                    "grant_type": "refresh_token",
                    "refresh_token": self._token["refresh_token"],
                    **self._client(),
                })
                if r.status_code in (400, 401):
                    log.warning("spotify refresh rejected: %s", r.text[:200])
                    self.logout()
                    raise SpotifyAuthError("Spotify-Verbindung abgelaufen")
                r.raise_for_status()
                self._store(r.json())
            return self._token["access_token"]

    # --- API ---------------------------------------------------------------

    async def _request(self, method: str, path: str, **kw) -> httpx.Response:
        token = await self._access_token()
        r = await self.http.request(method, API + path, headers={"Authorization": f"Bearer {token}"}, **kw)
        if r.status_code == 401:  # token revoked/expired early: refresh once
            token = await self._access_token(force_refresh=True)
            r = await self.http.request(method, API + path, headers={"Authorization": f"Bearer {token}"}, **kw)
        return r

    async def profile(self) -> dict | None:
        """Who is signed in: name, picture, plan. Cached until the next login."""
        if not self._token:
            return None
        if self._profile is None:
            r = await self._request("GET", "/me")
            r.raise_for_status()
            me = r.json()
            images = sorted(me.get("images") or [], key=lambda i: i.get("width") or 0)
            self._profile = {
                "name": me.get("display_name") or me.get("id") or "",
                "image": (next((i for i in images if (i.get("width") or 0) >= 64), images[-1])["url"]
                          if images else None),
                "product": me.get("product"),  # "premium", "free" or None (older login)
                "url": (me.get("external_urls") or {}).get("spotify"),
            }
        return self._profile

    async def current_playback(self) -> dict | None:
        r = await self._request("GET", "/me/player", params={"additional_types": "track,episode"})
        if r.status_code == 204:
            return None
        r.raise_for_status()  # before the empty-body check: a 429 has no body either
        return r.json() if r.content else None

    async def queue(self) -> dict | None:
        """The user's queue: {"currently_playing": item, "queue": [items]}."""
        r = await self._request("GET", "/me/player/queue")
        if r.status_code == 204:
            return None
        r.raise_for_status()
        return r.json() if r.content else None

    async def command(self, cmd: str) -> None:
        routes = {
            "play": ("PUT", "/me/player/play"),
            "pause": ("PUT", "/me/player/pause"),
            "next": ("POST", "/me/player/next"),
            "previous": ("POST", "/me/player/previous"),
        }
        if cmd not in routes:
            raise ValueError(cmd)
        method, path = routes[cmd]
        r = await self._request(method, path)
        if r.status_code not in (200, 202, 204):
            raise httpx.HTTPStatusError(f"Spotify {cmd}: {r.status_code}", request=r.request, response=r)


def parse_playback(data: dict | None, fetched_at: float, min_size: int = 64) -> Playback | None:
    """Turn a /me/player response into a Playback, or None if nothing is loaded."""
    if not data or not data.get("item"):
        return None
    item = data["item"]
    if item.get("type") == "episode":
        images = item.get("images") or (item.get("show") or {}).get("images") or []
        artist = (item.get("show") or {}).get("name", "")
        album = artist
    else:
        images = (item.get("album") or {}).get("images") or []
        artist = ", ".join(a.get("name", "") for a in item.get("artists") or [])
        album = (item.get("album") or {}).get("name", "")
    # Smallest image that is still at least 64 px; largest one for the web UI.
    by_size = sorted(images, key=lambda i: i.get("width") or 0)
    small = next((i for i in by_size if (i.get("width") or 0) >= min_size), by_size[-1] if by_size else None)
    large = by_size[-1] if by_size else None
    playing = bool(data.get("is_playing"))
    return Playback(
        track_id=item.get("id") or item.get("uri") or item.get("name", ""),
        track=item.get("name", ""),
        artist=artist,
        album=album,
        art_url=(small or {}).get("url", ""),
        art_url_large=(large or {}).get("url", ""),
        duration_ms=int(item.get("duration_ms") or 0),
        progress_ms=int(data.get("progress_ms") or 0),
        fetched_at=fetched_at,
        is_playing=playing,
        last_playing=fetched_at if playing else 0.0,
    )


def next_poll_delay(pb: Playback | None, t: float, last_active: float | None = None) -> float:
    if pb is None or not pb.is_playing:
        recent = last_active is not None and t - last_active < ACTIVE_WINDOW
        return POLL_PAUSED if recent else POLL_IDLE
    if pb.duration_ms:
        remaining = (pb.duration_ms - pb.progress_at(t)) / 1000
        return max(1.0, min(POLL_PLAYING, remaining + TRACK_END_MARGIN))
    return POLL_PLAYING


class SpotifySource:
    """Background task that keeps ``state.playback`` up to date."""

    def __init__(self, client: SpotifyClient, state: AppState, art: ArtCache, clock: Callable[[], float] = time.monotonic):
        self.client = client
        self.state = state
        self.art = art
        self.clock = clock
        self._wake = asyncio.Event()
        self._stop = asyncio.Event()
        self._last_active: float | None = None  # monotonic: music last seen playing
        self._errors = 0
        self._tasks: set[asyncio.Task] = set()

    def wake(self) -> None:
        """Poll right away (after login or a playback command)."""
        self._wake.set()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()

    async def poll_once(self) -> float:
        """One poll; updates state; returns the delay until the next poll."""
        if not self.client.configured:
            self.state.spotify_status = "unconfigured"
            return 3600
        if not self.client.linked:
            self.state.spotify_status = "unlinked"
            self.state.playback = None
            return 3600
        sent = self.clock()
        try:
            data = await self.client.current_playback()
        except SpotifyAuthError:
            self.state.spotify_status = "relink"
            self.state.playback = None
            return 3600
        except httpx.HTTPStatusError as e:
            self._errors += 1
            self.state.spotify_status = "error"
            if e.response.status_code == 429:
                return min(POLL_MAX_BACKOFF, float(e.response.headers.get("Retry-After", 30)))
            return self._backoff()
        except httpx.HTTPError as e:  # network down, DNS, timeout
            log.info("spotify poll failed: %s", e)
            self._errors += 1
            self.state.spotify_status = "error"
            return self._backoff()

        self._errors = 0
        self.state.spotify_status = "ok"
        t = self.clock()
        # Spotify's progress_ms is the position when the request reached it (measured on the
        # Pi: request sent + ~25 ms, independent of the round trip), not when the answer came
        new = parse_playback(data, sent + REQUEST_ARRIVAL_S, max(self.art.size))
        old = self.state.playback
        if new is not None:
            if old is not None:
                if old.track_id == new.track_id and old.art_url == new.art_url:
                    new.art, new.accent = old.art, old.accent
                if not new.is_playing:
                    new.last_playing = old.last_playing
            if new.art is None and new.art_url:
                new.art, new.accent = self.art.get_cached(new.art_url)
                if new.art is None:
                    task = asyncio.create_task(self._load_art(new))
                    self._tasks.add(task)
                    task.add_done_callback(self._tasks.discard)
        elif old is not None and old.is_playing:
            # Playback vanished (device switched off): show it as paused for one
            # more poll so the pause grace period applies, then go idle.
            old.progress_ms, old.fetched_at, old.is_playing = old.progress_at(t), t, False
            new = old
        self.state.playback = new
        if new is not None and new.is_playing:
            self._last_active = t
        return next_poll_delay(new, t, self._last_active)

    async def _load_art(self, pb: Playback) -> None:
        art, accent = await self.art.fetch(pb.art_url)
        current = self.state.playback
        if current is not None and current.art_url == pb.art_url:
            current.art, current.accent = art, accent

    def _backoff(self) -> float:
        return min(POLL_MAX_BACKOFF, 5.0 * 2 ** min(self._errors - 1, 5))

    async def run(self) -> None:
        while not self._stop.is_set():
            self._wake.clear()  # before polling, so a wake() during the poll is not lost
            delay = await self.poll_once()
            try:
                await asyncio.wait_for(self._wake.wait(), timeout=delay)
            except asyncio.TimeoutError:
                pass
