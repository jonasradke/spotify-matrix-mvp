"""Web UI (German), JSON API and live preview, behind a password login.

Security model:
- Every page, API route and the preview websocket require a valid session cookie,
  except /login, /health and static assets.
- Session cookies are HttpOnly, SameSite=Lax and Secure over HTTPS.
- State-changing requests must not come from another site (Origin check), and the
  JSON API only accepts application/json bodies, which plain HTML forms cannot send.
- No user input ever reaches a shell. Reboot/poweroff run fixed commands via sudo.
"""

from __future__ import annotations

import asyncio
import hashlib
import ssl
import html as htmllib
import mimetypes
import subprocess
import time
from datetime import datetime
from importlib.resources import files
from pathlib import Path
from typing import Callable
from urllib.parse import parse_qs, urlparse

import httpx
from fastapi import Depends, FastAPI, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from pydantic import BaseModel, Field

from .. import __version__, fonts
from .. import spotify_app as spotify_app_module
from ..auth import COOKIE, SESSION_DAYS, Auth, LoginLimiter, Pairing
from ..config import SettingsStore
from ..display.driver import EmulatorDriver
from ..countdown import upcoming
from ..screens import RenderContext
from ..sources.rain import describe, where
from . import looks
from ..sources.spotify import SpotifyAuthError
from ..state import AppState


class PlaybackIn(BaseModel):
    cmd: str = Field(pattern=r"^(play|pause|next|previous)$")


class PowerIn(BaseModel):
    on: bool


class PasswordIn(BaseModel):
    current: str = Field(max_length=200)
    new: str = Field(min_length=8, max_length=200)


class HelloIn(BaseModel):
    seconds: float = Field(default=20, ge=0, le=120)  # 0 hides it


class TestIn(BaseModel):
    seconds: float = Field(default=60, ge=0, le=600)


class CalibrateIn(BaseModel):
    seconds: float = Field(default=300, ge=0, le=1800)
    level: int = Field(default=160, ge=8, le=255)
    panel: int = Field(default=-1, ge=-1, le=23)


class SystemIn(BaseModel):
    action: str = Field(pattern=r"^(restart|reboot|poweroff)$")


PLACES_URL = "https://geocoding-api.open-meteo.com/v1/search"

SYSTEM_COMMANDS = {
    "reboot": ["sudo", "-n", "/usr/sbin/reboot"],
    "poweroff": ["sudo", "-n", "/usr/sbin/poweroff"],
}


# The web UI is a React app (frontend/), built on a PC into dist/ and committed:
# the panel only serves these files.
DIST = files("matrixd.web") / "dist"
mimetypes.add_type("font/woff2", ".woff2")
mimetypes.add_type("text/javascript", ".js")


def _page(name: str) -> str:
    return (DIST / name).read_text(encoding="utf-8")


def create_app(
    store: SettingsStore,
    state: AppState,
    preview: EmulatorDriver,
    compositor=None,
    spotify=None,
    spotify_source=None,
    auth: Auth | None = None,
    on_restart: Callable[[], None] | None = None,
    on_display_retry: Callable[[], None] | None = None,
    pairing: Pairing | None = None,
    credentials=None,
    mqtt=None,
    updater=None,
    web_host: str = "matrix.local",
    ca_file: Path | None = None,
) -> FastAPI:
    app = FastAPI(title="matrixd", docs_url=None, redoc_url=None, openapi_url=None)
    limiter = LoginLimiter()
    pairing = pairing or Pairing()

    def session_cookie(resp: Response, request: Request) -> None:
        resp.set_cookie(COOKIE, auth.new_session(), max_age=SESSION_DAYS * 86400, httponly=True,
                        samesite="lax", secure=request.url.scheme == "https", path="/")

    def logged_in(request: Request) -> bool:
        return auth is None or auth.valid_session(request.cookies.get(COOKIE))

    def require_user(request: Request) -> None:
        if not logged_in(request):
            raise HTTPException(401, "Nicht angemeldet")

    @app.middleware("http")
    async def same_origin_writes(request: Request, call_next):
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            origin = request.headers.get("origin")
            if origin and urlparse(origin).netloc != request.headers.get("host"):
                return JSONResponse({"detail": "Fremde Herkunft abgelehnt"}, status_code=403)
        response = await call_next(request)
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        return response

    user = [Depends(require_user)]

    # --- pages & login ---------------------------------------------------------

    @app.get("/", response_class=HTMLResponse)
    def index(request: Request):
        if not logged_in(request):
            return RedirectResponse("/login", status_code=303)
        return HTMLResponse(_page("index.html"))

    @app.get("/preview")
    def preview_page():
        return RedirectResponse("/", status_code=301)  # the preview now lives on the main page

    @app.get("/login", response_class=HTMLResponse)
    def login_page(request: Request):
        if auth is None or logged_in(request):
            return RedirectResponse("/", status_code=303)
        html = _page("login.html")
        if auth is not None and not auth.configured:
            auth.reload()  # the password may just have been set over SSH
        if auth is not None and not auth.configured:
            html = html.replace('data-mode="login"', 'data-mode="setup"', 1)
        html = html.replace('data-name="Matrix"', f'data-name="{htmllib.escape(store.current.system.name)}"', 1)
        return HTMLResponse(html)

    @app.get("/assets/{name}")
    def asset(name: str) -> Response:
        # file names carry a content hash, so they can be cached for good
        f = DIST / "assets" / name
        if "/" in name or "\\" in name or name.startswith(".") or not f.is_file():
            raise HTTPException(404)
        kind = mimetypes.guess_type(name)[0] or "application/octet-stream"
        return Response(f.read_bytes(), media_type=kind,
                        headers={"Cache-Control": "public, max-age=31536000, immutable"})

    @app.post("/setup")
    async def setup(request: Request):
        """First setup: pairing code from the panel + new password."""
        client = request.client.host if request.client else "?"
        if auth is None:
            return RedirectResponse("/", status_code=303)
        auth.reload()
        if auth.configured:
            return RedirectResponse("/login", status_code=303)
        wait = limiter.wait_seconds(client)
        if wait > 0:
            return RedirectResponse(f"/login?error=wait&s={int(wait) + 1}", status_code=303)
        form = parse_qs((await request.body()).decode("utf-8", "replace"))
        get = lambda k: (form.get(k) or [""])[0]  # noqa: E731
        if not pairing.check(get("code")):
            limiter.failed(client)
            state.pairing_code = pairing.code  # may have changed after too many tries
            return RedirectResponse("/login?error=code", status_code=303)
        password = get("password")
        if len(password) < 8:
            state.pairing_code = pairing.code
            return RedirectResponse("/login?error=short", status_code=303)
        if password != get("password2"):
            state.pairing_code = pairing.code
            return RedirectResponse("/login?error=mismatch", status_code=303)
        await asyncio.to_thread(auth.set_password, password)
        limiter.succeeded(client)
        state.pairing_code = None
        resp = RedirectResponse("/?welcome=1", status_code=303)
        session_cookie(resp, request)
        return resp

    @app.post("/login")
    async def login(request: Request):
        client = request.client.host if request.client else "?"
        if auth is None:
            return RedirectResponse("/", status_code=303)
        wait = limiter.wait_seconds(client)
        if wait > 0:
            return RedirectResponse(f"/login?error=wait&s={int(wait) + 1}", status_code=303)
        form = parse_qs((await request.body()).decode("utf-8", "replace"))
        password = (form.get("password") or [""])[0]
        auth.reload()  # pick up a password changed over SSH
        ok = await asyncio.to_thread(auth.check_password, password)
        if not ok:
            limiter.failed(client)
            return RedirectResponse("/login?error=1", status_code=303)
        limiter.succeeded(client)
        resp = RedirectResponse("/", status_code=303)
        session_cookie(resp, request)
        return resp

    @app.post("/logout")
    def logout():
        resp = RedirectResponse("/login", status_code=303)
        resp.delete_cookie(COOKIE, path="/")
        return resp

    @app.post("/api/logout-all", dependencies=user)
    def logout_all():
        """Sign out on every device, this one included (e.g. after losing a phone)."""
        if auth is not None:
            auth.revoke_sessions()
        resp = JSONResponse({"ok": True})
        resp.delete_cookie(COOKIE, path="/")
        return resp

    # files at the root of the build: app icons, manifest and the service worker (PWA)
    ROOT_FILES = {
        "icon.svg": "image/svg+xml",
        "icon-192.png": "image/png",
        "icon-512.png": "image/png",
        "icon-maskable.png": "image/png",
        "apple-touch-icon.png": "image/png",
        "manifest.webmanifest": "application/manifest+json",
        "sw.js": "text/javascript",
    }

    def root_file(name: str):
        def serve() -> Response:
            # the service worker must be re-checked on every load so updates arrive right away
            cache = "no-cache" if name == "sw.js" else "public, max-age=86400"
            return Response((DIST / name).read_bytes(), media_type=ROOT_FILES[name],
                            headers={"Cache-Control": cache})
        return serve

    for _name in ROOT_FILES:
        app.add_api_route(f"/{_name}", root_file(_name), methods=["GET"])

    @app.get("/health")
    def health(request: Request) -> dict:
        """Alive? (no login: the update script and the restart page ask). Details only from the Pi itself."""
        out = {"ok": True, "display": "error" if state.display_error else "ok"}
        if request.client and request.client.host in ("127.0.0.1", "::1"):
            out.update(screen=compositor.current_key if compositor else None,
                       frames=compositor.frames_rendered if compositor else None)
        return out

    # --- API -------------------------------------------------------------------

    @app.get("/api/fonts", dependencies=user)
    def list_fonts() -> list[dict]:
        return [{"id": k, "name": v} for k, v in fonts.FAMILIES.items()]

    @app.get("/api/fonts/{fam}.png", dependencies=user)
    def font_sample(fam: str) -> Response:
        if fam not in fonts.FAMILIES:
            raise HTTPException(404, "Unbekannte Schrift")
        return Response(_font_sample(fam), media_type="image/png", headers={"Cache-Control": "max-age=86400"})

    @app.get("/api/state", dependencies=user)
    def get_state() -> dict:
        return {
            "version": __version__,
            "commit": (updater.current() or "")[:7] if updater else "",
            "updating": state.updating,
            "display_error": state.display_error,
            "screen": compositor.current_key if compositor else None,
            "on": not state.switched_off,
            # Home Assistant connected: it controls night and sleep, the web UI says so
            "ha": bool(mqtt and mqtt.status == "Verbunden"),
            "info": {part: state.info.fresh(part, time.monotonic()) for part in ("weather", "room")},
            "auto": _auto_state(),
            "rain": {"place": where(store.current, state, time.monotonic()) is not None,
                     "text": describe(state.rain, datetime.now().astimezone(), time.monotonic())},
            "spotify": state.spotify_status,
            "settings": store.current.to_dict(),
            "size": [preview.width, preview.height],
            "pi_model": state.pi_model,
            # seconds the startup screen / test pattern still show (for the buttons)
            "hello_left": round(max(0.0, state.hello_until - time.monotonic()), 1),
            "test_left": round(max(0.0, state.test_until - time.monotonic()), 1),
            "calibrate_left": round(max(0.0, state.calibrate_until - time.monotonic()), 1),
            "tuning": state.tuning,
            "refresh": state.refresh_info,
            "fun": _fun_state(),
        }

    def _fun_state() -> dict:
        """Pet, listening stats, countdowns and the game, for the web UI."""
        now = datetime.now()
        pet = None
        if state.pet is not None:
            pet = state.pet.summary()
            screen = compositor.screens.get("pet") if compositor else None
            if screen is not None:
                ctx = RenderContext(preview.width, preview.height, now, time.monotonic(), store.current, state)
                pet["mood"] = screen.mood(ctx)
        return {
            "pet": pet,
            "stats": state.stats.summary(now.date()) if state.stats is not None else None,
            "countdowns": upcoming(store.current.idle.countdowns, now.date()),
            "game": state.game.status() if state.game is not None else None,
        }

    @app.post("/api/pet/{action}", dependencies=user)
    def pet_action(action: str) -> dict:
        if state.pet is None or action not in ("feed", "pet"):
            raise HTTPException(404, "Unbekannt")
        state.pet.feed() if action == "feed" else state.pet.pet()
        return {"ok": True}

    @app.get("/api/looks/{kind}/{look}.gif", dependencies=user)
    async def look_preview(kind: str, look: str) -> Response:
        try:
            data = await asyncio.to_thread(looks.render, kind, look, store.current, (preview.width, preview.height))
        except KeyError:
            raise HTTPException(404, "Unbekannt")
        return Response(data, media_type="image/gif", headers={"Cache-Control": "max-age=3600"})

    def _auto_state() -> dict:
        """Automatic brightness: what it shows now, from what, and how long a manual value holds."""
        auto = compositor.auto if compositor else None
        if auto is None or not store.current.display.auto_brightness:
            return {"on": False}
        t = time.monotonic()
        value = auto.target(t)
        r = auto.reading
        return {"on": True, "active": auto.active, "brightness": value,
                "source": r.source if r and auto.active else None, "learned": len(auto.learned.offsets),
                "paused_left": round(max(0.0, state.auto_paused_until - time.time()))}

    @app.post("/api/brightness/forget", dependencies=user)
    def auto_forget() -> dict:
        """Forget what the automatic brightness learned from manual changes."""
        if compositor:
            compositor.auto.forget()
        return {"ok": True}

    @app.post("/api/brightness/auto", dependencies=user)
    def auto_resume() -> dict:
        """Hand the brightness back to the automatic now (ends the pause after a manual change)."""
        if compositor:
            compositor.auto.resume()
        return {"ok": True}

    @app.patch("/api/settings", dependencies=user)
    def patch_settings(patch: dict) -> dict:
        return store.update(patch).to_dict()

    @app.post("/api/power", dependencies=user)
    def set_power(p: PowerIn) -> dict:
        state.switched_off = not p.on
        return {"ok": True}

    @app.post("/api/display/retry", dependencies=user)
    async def display_retry() -> dict:
        if on_display_retry is None:
            raise HTTPException(501, "Nicht verfügbar")
        asyncio.get_running_loop().call_later(0.5, on_display_retry)
        return {"ok": True}

    @app.get("/api/places", dependencies=user)
    async def places(q: str = "") -> list[dict]:
        """Places matching a typed name (Open-Meteo place search), for weather and the sun."""
        q = q.strip()[:80]
        if len(q) < 2:
            return []
        try:
            async with httpx.AsyncClient(timeout=10) as http:
                r = await http.get(PLACES_URL, params={"name": q, "count": 6, "language": "de", "format": "json"})
                r.raise_for_status()
                found = r.json().get("results") or []
        except (httpx.HTTPError, ValueError):
            raise HTTPException(502, "Ortssuche nicht erreichbar")
        out = []
        for p in found:
            try:
                where = ", ".join(x for x in (p.get("admin1"), p.get("country")) if x and x != p["name"])
                out.append({"name": p["name"], "where": where,
                            "latitude": round(float(p["latitude"]), 3), "longitude": round(float(p["longitude"]), 3)})
            except (KeyError, TypeError, ValueError):
                continue
        return out

    @app.post("/api/system", dependencies=user)
    async def system(s: SystemIn) -> dict:
        if s.action == "restart":
            if on_restart is None:
                raise HTTPException(501, "Neustart nicht verfügbar")
            asyncio.get_running_loop().call_later(0.5, on_restart)
            return {"ok": True}
        try:
            await asyncio.to_thread(subprocess.run, SYSTEM_COMMANDS[s.action], check=True, timeout=10)
        except Exception:
            raise HTTPException(500, "Befehl fehlgeschlagen (sudo-Regel fehlt?)")
        return {"ok": True}

    @app.post("/api/password", dependencies=user)
    async def change_password(p: PasswordIn, request: Request):
        if auth is None:
            raise HTTPException(501, "Keine Anmeldung aktiv")
        if not await asyncio.to_thread(auth.check_password, p.current):
            raise HTTPException(400, "Das aktuelle Passwort stimmt nicht")
        await asyncio.to_thread(auth.set_password, p.new)
        resp = JSONResponse({"ok": True})
        session_cookie(resp, request)  # every other session is logged out now
        return resp

    def ca_der() -> bytes | None:
        try:
            return ssl.PEM_cert_to_DER_cert(ca_file.read_text(encoding="ascii")) if ca_file else None
        except (OSError, ValueError):
            return None

    @app.get("/ca.crt")
    def ca_cert() -> Response:
        """The Matrix's own certificate authority, to install on phones and PCs (public, no login)."""
        der = ca_der()
        if der is None:
            raise HTTPException(404)
        name = web_host.split(".")[0] or "matrix"
        return Response(der, media_type="application/x-x509-ca-cert",
                        headers={"Content-Disposition": f'attachment; filename="{name}-ca.crt"',
                                 "Cache-Control": "no-cache"})

    @app.post("/api/hello", dependencies=user)
    def show_hello(h: HelloIn) -> dict:
        """Show the startup screen (logo and address) again."""
        state.hello_from = time.monotonic()
        state.hello_until = state.hello_from + h.seconds if h.seconds else 0.0
        if h.seconds:
            state.test_until = state.calibrate_until = 0.0  # one at a time: the newest wins
        return {"ok": True}

    @app.post("/api/testpattern", dependencies=user)
    def test_pattern(h: TestIn) -> dict:
        """Show the test pattern for finding panel faults; seconds=0 ends it."""
        state.test_until = time.monotonic() + h.seconds if h.seconds else 0.0
        if h.seconds:
            state.hello_until = state.calibrate_until = 0.0  # one at a time: the newest wins
        return {"ok": True}

    @app.post("/api/calibrate", dependencies=user)
    def calibrate(h: CalibrateIn) -> dict:
        """Show an even grey field to match the panels; seconds=0 ends it."""
        state.calibrate_until = time.monotonic() + h.seconds if h.seconds else 0.0
        state.calibrate_level = h.level
        state.calibrate_panel = h.panel
        if h.seconds:
            state.test_until = state.hello_until = 0.0  # one at a time: the newest wins
        return {"ok": True}

    def setup_info() -> dict:
        c = credentials.current if credentials else None
        return {
            "web_host": web_host,
            "redirect_uri": spotify.redirect_uri if spotify else f"https://{web_host}/callback",
            "credentials": c.public() if c else None,
            "shared_app": bool(spotify_app_module.CLIENT_ID),
            "own_app": bool(c and c.spotify_client_id),
            "spotify": state.spotify_status,
            "mqtt": mqtt.status if mqtt else "Aus",
            "mqtt_node": mqtt.node_id if mqtt else None,
            "ca_fingerprint": (lambda d: d and ":".join(f"{b:02X}" for b in hashlib.sha256(d).digest()))(ca_der()),
        }

    @app.get("/api/setup", dependencies=user)
    def get_setup() -> dict:
        return setup_info()

    @app.patch("/api/credentials", dependencies=user)
    def patch_credentials(patch: dict) -> dict:
        if credentials is None:
            raise HTTPException(501, "Nicht verfügbar")
        try:
            credentials.update(patch)
        except ValueError as e:
            raise HTTPException(400, str(e))
        return setup_info()

    # --- updates -----------------------------------------------------------------

    def update_info() -> dict:
        if updater is None:
            return {"managed": False}
        a = updater.available
        return {
            "managed": updater.managed(),
            "current": updater.current(),
            "available": None if a is None else {"sha": a.sha, "behind": a.behind, "changes": a.changes,
                                                 "checked_at": a.checked_at},
            "check_error": updater.check_error,
            "last": updater.last_result(),
            "pending": updater.pending() or state.updating,
            "branch": store.current.system.branch,
        }

    @app.get("/api/update", dependencies=user)
    def get_update() -> dict:
        return update_info()

    @app.post("/api/update/check", dependencies=user)
    async def check_update() -> dict:
        if updater is None:
            raise HTTPException(501, "Nicht verfügbar")
        await updater.check()
        return update_info()

    @app.get("/api/update/news", dependencies=user)
    async def update_news() -> dict:
        """What the last update brought, for 'Neu in dieser Version'."""
        last = updater.last_result() if updater else None
        current = updater.current() if updater else None
        if not last or last.get("state") != "ok" or not last.get("from") or not current                 or not current.startswith(last.get("to") or "-"):
            return {"changes": [], "at": None}
        try:
            changes = await updater.changes_between(last["from"], last["to"])
        except (httpx.HTTPError, KeyError, ValueError):
            changes = []
        return {"changes": changes, "at": last.get("at")}

    @app.post("/api/update/install", dependencies=user)
    def install_update() -> dict:
        if updater is None or not updater.managed():
            raise HTTPException(501, "Updates gibt es nur auf dem installierten Panel")
        updater.request_install()
        state.updating = True
        return update_info()

    # --- Spotify ---------------------------------------------------------------

    def _spotify():
        if spotify is None or not spotify.configured:
            raise HTTPException(503, "Spotify ist nicht konfiguriert (Client-ID/Secret in .env fehlen)")
        return spotify

    @app.get("/spotify/login", dependencies=user)
    def spotify_login() -> RedirectResponse:
        return RedirectResponse(_spotify().authorize_url(), status_code=303)

    @app.get("/callback")
    async def spotify_callback(request: Request, code: str = "", state_: str = Query("", alias="state"),
                               error: str = "") -> RedirectResponse:
        if not logged_in(request):
            return RedirectResponse("/login", status_code=303)
        client = _spotify()
        if error or not code:
            return RedirectResponse("/?spotify=error", status_code=303)
        try:
            await client.finish_login(code, state_)
        except Exception:
            return RedirectResponse("/?spotify=error", status_code=303)
        if spotify_source:
            spotify_source.wake()
        return RedirectResponse("/?spotify=ok", status_code=303)

    @app.post("/spotify/logout", dependencies=user)
    def spotify_logout() -> dict:
        _spotify().logout()
        if spotify_source:
            spotify_source.wake()
        return {"ok": True}

    @app.get("/api/spotify/profile", dependencies=user)
    async def spotify_profile() -> dict:
        if spotify is None or not spotify.configured or not spotify.linked:
            return {"profile": None}
        try:
            return {"profile": await spotify.profile()}
        except (httpx.HTTPError, SpotifyAuthError, KeyError, ValueError):
            return {"profile": None}

    @app.get("/api/now_playing", dependencies=user)
    def now_playing() -> dict:
        pb = state.playback
        if pb is None:
            return {"is_playing": False, "track_name": None, "artist_name": None, "album_art": None,
                    "progress_ms": 0, "duration_ms": 0, "spotify": state.spotify_status}
        return {
            "is_playing": pb.is_playing,
            "track_name": pb.track,
            "artist_name": pb.artist,
            "album_name": pb.album,
            "album_art": pb.art_url_large or pb.art_url,
            "accent": "#%02X%02X%02X" % pb.accent if pb.accent else None,
            "progress_ms": pb.progress_at(time.monotonic()),
            "duration_ms": pb.duration_ms,
            "spotify": state.spotify_status,
        }

    @app.post("/api/playback", dependencies=user)
    async def playback(p: PlaybackIn) -> dict:
        client = _spotify()
        try:
            await client.command(p.cmd)
        except httpx.HTTPStatusError as e:
            code = e.response.status_code
            raise HTTPException(502, "Spotify Premium wird für die Steuerung benötigt" if code == 403
                                else f"Spotify-Fehler {code}")
        except Exception:
            raise HTTPException(502, "Spotify nicht erreichbar")
        if spotify_source:
            spotify_source.wake()
        return {"ok": True}

    # --- games ---------------------------------------------------------------------

    @app.websocket("/ws/game")
    async def ws_game(ws: WebSocket) -> None:
        """The phone as a controller: {"start": "snake"}, {"key": "left"}, {"quit": true};
        sends the game status (score, game over, high scores) whenever it changes."""
        origin = ws.headers.get("origin")
        if (auth is not None and not auth.valid_session(ws.cookies.get(COOKIE))) or \
                (origin and urlparse(origin).netloc != ws.headers.get("host")) or state.game is None:
            await ws.close(code=4401)
            return
        await ws.accept()
        arcade = state.game

        async def push() -> None:
            last = None
            while True:
                arcade.playing(time.monotonic())  # ends an abandoned game
                status = arcade.status()
                if status != last:
                    await ws.send_json(status)
                    last = status
                await asyncio.sleep(0.15)

        async def receive() -> None:
            while True:
                msg = await ws.receive_json()
                if not isinstance(msg, dict):
                    continue
                if isinstance(msg.get("start"), str):
                    arcade.start(msg["start"])
                elif isinstance(msg.get("key"), str):
                    arcade.key(msg["key"])
                elif msg.get("quit"):
                    arcade.quit()

        tasks = [asyncio.create_task(push()), asyncio.create_task(receive())]
        try:
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        except Exception:  # noqa: BLE001
            pass
        finally:
            for t in tasks:
                t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    # --- live preview --------------------------------------------------------------

    @app.websocket("/ws/preview")
    async def ws_preview(ws: WebSocket) -> None:
        """Streams raw RGB frames (width*height*3 bytes) whenever the panel changes."""
        origin = ws.headers.get("origin")
        if (auth is not None and not auth.valid_session(ws.cookies.get(COOKIE))) or \
                (origin and urlparse(origin).netloc != ws.headers.get("host")):
            await ws.close(code=4401)
            return
        await ws.accept()
        await ws.send_json({"width": preview.width, "height": preview.height})

        async def send_frames() -> None:
            seq = -1
            while True:
                new_seq, data = await preview.wait_for_frame(seq)
                if new_seq != seq:
                    seq = new_seq
                    await ws.send_bytes(data)

        async def until_closed() -> None:
            # Without this, a closed connection is only noticed at the next frame; when
            # no frame comes (the panel is idle, or we are shutting down) the handler
            # would wait forever and keep the server from stopping.
            while (await ws.receive())["type"] != "websocket.disconnect":
                pass

        tasks = [asyncio.create_task(send_frames()), asyncio.create_task(until_closed())]
        try:
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for t in tasks:
                t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    return app


def create_redirect_app(https_port: int) -> FastAPI:
    """Plain-HTTP app that sends everything to HTTPS."""
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @app.api_route("/{path:path}", methods=["GET", "HEAD", "POST"])
    def to_https(request: Request, path: str):
        host = (request.headers.get("host") or "matrix.local").split(":")[0]
        port = "" if https_port == 443 else f":{https_port}"
        query = f"?{request.url.query}" if request.url.query else ""
        return RedirectResponse(f"https://{host}{port}/{path}{query}", status_code=301)

    return app


def _font_sample(fam: str, size: int = 64) -> bytes:
    """A 64x64 frame in the given font: time, date and a line of text, as the panel shows them."""
    import io

    from PIL import Image, ImageDraw

    from ..screens.clock import time_font

    img = Image.new("RGB", (size, size))
    d = ImageDraw.Draw(img)
    big, sp = time_font(size, 26, fam=fam)  # explicit family: never touch the panel's active one
    small = fonts.get(1, fam)
    y = 6
    fonts.draw_centered(d, size, y, "21:47", (30, 215, 96), spacing=sp, font=big)
    y += big.cap + 7
    fonts.draw_centered(d, size, y, "Fr 04.12.", (18, 129, 58), font=small)
    y += small.line_height + 3
    fonts.draw_centered(d, size, y, "Hallo Welt", (230, 230, 230), font=small)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()
