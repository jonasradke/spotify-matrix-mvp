"""HTTP API + live preview.

Phase 1: the live preview (emulator) page and a small JSON API to drive it.
Phase 3 adds the full German settings UI and a login in front of /api.
Until then the server only listens on 127.0.0.1 (see app.py).
"""

from __future__ import annotations

import time
from importlib.resources import files

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from ..config import SettingsStore
from ..display.driver import EmulatorDriver
from ..state import AppState, Message


class MessageIn(BaseModel):
    text: str = Field(min_length=1, max_length=280)
    color: str = Field(default="#FFFFFF", pattern=r"^#[0-9a-fA-F]{6}$")
    seconds: float = Field(default=10, gt=0, le=3600)


class ModeIn(BaseModel):
    mode: str | None = Field(default=None, pattern=r"^(clock|clock_date|off)$")


def create_app(store: SettingsStore, state: AppState, preview: EmulatorDriver, compositor=None) -> FastAPI:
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
