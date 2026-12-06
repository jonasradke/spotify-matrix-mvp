"""Small animated previews (GIF) of the idle screens, for the pickers in the web UI.

Rendered once per look, colour, font and panel size with made-up weather, then cached.
"""

from __future__ import annotations

import dataclasses
import io
import threading
from datetime import datetime

from PIL import Image

from .. import fonts
from ..config import AMBIENT_STYLES, CLOCK_STYLES, Settings
from ..keep import Keep
from ..pet import Pet
from ..state import AppState

FRAMES = 36
STEP = 1 / 12  # seconds per frame

LOOKS = {"clock": CLOCK_STYLES, "ambient": tuple(a for a in AMBIENT_STYLES if a != "shuffle"),
         "idle": ("clock_info", "pet")}

_cache: dict[tuple, bytes] = {}
_lock = threading.Lock()


def _demo_state() -> AppState:
    st = AppState()
    st.info.update({"weather": {"temp": 8, "condition": "partlycloudy", "high": 11, "low": 4},
                    "room": {"temp": 21.5, "humidity": 46, "co2": 720}}, 0.0)
    st.pet = Pet(Keep(None), wall=lambda: 1_000_000.0, clock=lambda: 0.0)
    return st


def render(kind: str, look: str, settings: Settings, size: tuple[int, int]) -> bytes:
    if look not in LOOKS.get(kind, ()):
        raise KeyError(look)
    if kind == "ambient":
        size = (64, 64)  # patterns are scaled anyway: a quarter of the bytes
    key = (kind, look, settings.idle.color, settings.display.font, size)
    with _lock:
        if key in _cache:
            return _cache[key]
    from ..screens import RenderContext, default_screens

    idle = {"clock": {"mode": "clock", "clock": look}, "ambient": {"mode": "ambient", "ambient": look},
            "idle": {"mode": look}}[kind]
    s = dataclasses.replace(settings, idle=dataclasses.replace(settings.idle, **idle))
    screens = default_screens()
    screen = screens["clock" if kind == "clock" else ("ambient" if kind == "ambient" else look)]
    state = _demo_state()
    now = datetime.now().replace(hour=14, minute=37, second=12)
    if look == "scene":
        now = now.replace(hour=12)
    fonts.use(s.display.font)
    frames = []
    warm = 60 if look in ("fireworks", "life", "code", "stars") else 0  # let these fill up first
    for i in range(-warm, FRAMES):
        t = 100.0 + i * STEP
        img = screen.render(RenderContext(size[0], size[1], now, t, s, state))
        if i >= 0:
            frames.append(img.convert("P", palette=Image.Palette.ADAPTIVE, colors=96))
    buf = io.BytesIO()
    frames[0].save(buf, "GIF", save_all=True, append_images=frames[1:], duration=int(STEP * 1000), loop=0,
                   optimize=False, disposal=1)
    data = buf.getvalue()
    with _lock:
        if len(_cache) > 64:
            _cache.clear()
        _cache[key] = data
    return data
