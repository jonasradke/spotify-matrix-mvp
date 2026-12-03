"""HTTP API + live preview.

Phase 1: the live preview (emulator) page and a small JSON API to drive it.
Phase 3 adds the full German settings UI and a login in front of /api.
Until then the server only listens on 127.0.0.1 (see app.py).
"""

from __future__ import annotations

import time
from importlib.resources import files

import httpx
from fastapi import FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import BaseModel, Field

from ..config import SettingsStore
from ..display.driver import EmulatorDriver
from ..state import AppState, Message


class MessageIn(BaseModel):
    text: str = Field(min_length=1, max_length=280)
    color: str = Field(default="#FFFFFF", pattern=r"^#[0-9a-fA-F]{6}$")
    seconds: float = Field(default=10, gt=0, le=3600)


class PlaybackIn(BaseModel):
    cmd: str = Field(pattern=r"^(play|pause|next|previous)$")


class ModeIn(BaseModel):
    mode: str | None = Field(default=None, pattern=r"^(clock|clock_date|off)$")


def create_app(store: SettingsStore, state: AppState, preview: EmulatorDriver, compositor=None,
               spotify=None, spotify_source=None) -> FastAPI:
    app = FastAPI(title="matrixd", docs_url=None, redoc_url=None)
    static = files("matrixd.web") / "static"

    @app.get("/", response_class=HTMLResponse)
    @app.get("/preview", response_class=HTMLResponse)
    def preview_page() -> str:
        return (static / "preview.html").read_text(encoding="utf-8")

    @app.get("/health")
    def health() -> dict:
        return {
            "ok": True,
            "screen": compositor.current_key if compositor else None,
            "frames": compositor.frames_rendered if compositor else None,
        }

    @app.get("/api/state")
    def get_state() -> dict:
        return {
            "screen": compositor.current_key if compositor else None,
            "force_mode": state.force_mode,
            "spotify": state.spotify_status,
            "message": state.message.text if state.message and state.message.until > time.monotonic() else None,
            "settings": store.current.to_dict(),
        }

    @app.patch("/api/settings")
    def patch_settings(patch: dict) -> dict:
        return store.update(patch).to_dict()

    @app.post("/api/message")
    def post_message(m: MessageIn) -> dict:
        state.message = Message(m.text, m.color.upper(), time.monotonic() + m.seconds)
        return {"ok": True}

    @app.delete("/api/message")
    def clear_message() -> dict:
        state.message = None
        return {"ok": True}

    @app.post("/api/mode")
    def set_mode(m: ModeIn) -> dict:
        state.force_mode = m.mode
        return {"ok": True}

    # --- Spotify ---------------------------------------------------------------

    def _spotify():
        if spotify is None or not spotify.configured:
            raise HTTPException(503, "Spotify ist nicht konfiguriert (Client-ID/Secret in .env fehlen)")
        return spotify

    @app.get("/spotify/login")
    def spotify_login() -> RedirectResponse:
        return RedirectResponse(_spotify().authorize_url(), status_code=303)

    @app.get("/callback")
    async def spotify_callback(code: str = "", state_: str = Query("", alias="state"), error: str = "") -> RedirectResponse:
        client = _spotify()
        if error or not code:
            return RedirectResponse(f"/?spotify=error", status_code=303)
        try:
            await client.finish_login(code, state_)
        except Exception:
            return RedirectResponse("/?spotify=error", status_code=303)
        if spotify_source:
            spotify_source.wake()
        return RedirectResponse("/?spotify=ok", status_code=303)

    @app.post("/spotify/logout")
    def spotify_logout() -> dict:
        _spotify().logout()
        if spotify_source:
            spotify_source.wake()
        return {"ok": True}

    @app.get("/api/now_playing")
    def now_playing() -> dict:
        pb = state.playback
        t = time.monotonic()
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
            "progress_ms": pb.progress_at(t),
            "duration_ms": pb.duration_ms,
            "spotify": state.spotify_status,
        }

    @app.post("/api/playback")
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

    @app.websocket("/ws/preview")
    async def ws_preview(ws: WebSocket) -> None:
        """Streams raw RGB frames (width*height*3 bytes) whenever the panel changes."""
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
