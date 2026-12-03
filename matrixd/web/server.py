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
import subprocess
import time
from importlib.resources import files
from typing import Callable
from urllib.parse import parse_qs, urlparse

import httpx
from fastapi import Depends, FastAPI, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from pydantic import BaseModel, Field

from .. import __version__
from ..auth import COOKIE, SESSION_DAYS, Auth, LoginLimiter
from ..config import SettingsStore
from ..display.driver import EmulatorDriver
from ..state import AppState, Message

STATIC = files("matrixd.web") / "static"


class MessageIn(BaseModel):
    text: str = Field(min_length=1, max_length=280)
    color: str = Field(default="#FFFFFF", pattern=r"^#[0-9a-fA-F]{6}$")
    seconds: float = Field(default=10, gt=0, le=3600)


class PlaybackIn(BaseModel):
    cmd: str = Field(pattern=r"^(play|pause|next|previous)$")


class ModeIn(BaseModel):
    mode: str | None = Field(default=None, pattern=r"^(clock|clock_date|off)$")


class SystemIn(BaseModel):
    action: str = Field(pattern=r"^(restart|reboot|poweroff)$")


SYSTEM_COMMANDS = {
    "reboot": ["sudo", "-n", "/usr/sbin/reboot"],
    "poweroff": ["sudo", "-n", "/usr/sbin/poweroff"],
}


def _page(name: str) -> str:
    return (STATIC / name).read_text(encoding="utf-8")


def create_app(
    store: SettingsStore,
    state: AppState,
    preview: EmulatorDriver,
    compositor=None,
    spotify=None,
    spotify_source=None,
    auth: Auth | None = None,
    on_restart: Callable[[], None] | None = None,
) -> FastAPI:
    app = FastAPI(title="matrixd", docs_url=None, redoc_url=None, openapi_url=None)
    limiter = LoginLimiter()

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
        if auth is not None and logged_in(request):
            return RedirectResponse("/", status_code=303)
        html = _page("login.html")
        if auth is not None and not auth.configured:
            auth.reload()  # the password may just have been set over SSH
        if auth is not None and not auth.configured:
            html = html.replace("<!--SETUP-->", '<p class="note">Noch kein Passwort gesetzt. Per SSH ausführen:<br>'
                                '<code>cd /opt/matrixd/current &amp;&amp; /opt/matrixd/venv/bin/python -m matrixd passwd --data-dir /var/lib/matrixd</code></p>')
        return HTMLResponse(html)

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
        resp.set_cookie(COOKIE, auth.new_session(), max_age=SESSION_DAYS * 86400, httponly=True,
                        samesite="lax", secure=request.url.scheme == "https", path="/")
        return resp

    @app.post("/logout")
    def logout():
        resp = RedirectResponse("/login", status_code=303)
        resp.delete_cookie(COOKIE, path="/")
        return resp

    @app.get("/icon.svg")
    def icon() -> Response:
        return Response(_page("icon.svg"), media_type="image/svg+xml",
                        headers={"Cache-Control": "public, max-age=86400"})

    @app.get("/manifest.webmanifest")
    def manifest() -> Response:
        return Response(_page("manifest.webmanifest"), media_type="application/manifest+json",
                        headers={"Cache-Control": "public, max-age=86400"})

    @app.get("/health")
    def health() -> dict:
        return {"ok": True, "screen": compositor.current_key if compositor else None,
                "frames": compositor.frames_rendered if compositor else None}

    # --- API -------------------------------------------------------------------

    @app.get("/api/state", dependencies=user)
    def get_state() -> dict:
        return {
            "version": __version__,
            "screen": compositor.current_key if compositor else None,
            "force_mode": state.force_mode,
            "spotify": state.spotify_status,
            "message": state.message.text if state.message and state.message.until > time.monotonic() else None,
            "settings": store.current.to_dict(),
            "size": [preview.width, preview.height],
        }

    @app.patch("/api/settings", dependencies=user)
    def patch_settings(patch: dict) -> dict:
        return store.update(patch).to_dict()

    @app.post("/api/message", dependencies=user)
    def post_message(m: MessageIn) -> dict:
        state.message = Message(m.text, m.color.upper(), time.monotonic() + m.seconds)
        return {"ok": True}

    @app.delete("/api/message", dependencies=user)
    def clear_message() -> dict:
        state.message = None
        return {"ok": True}

    @app.post("/api/mode", dependencies=user)
    def set_mode(m: ModeIn) -> dict:
        state.force_mode = m.mode
        return {"ok": True}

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
        seq = -1
        try:
            while True:
                new_seq, data = await preview.wait_for_frame(seq)
                if new_seq != seq:
                    seq = new_seq
                    await ws.send_bytes(data)
        except (WebSocketDisconnect, RuntimeError):
            pass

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
