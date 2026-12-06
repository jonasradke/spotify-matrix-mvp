"""A short notice over whatever the panel shows, e.g. which blind the R5 switch now moves.

Home Assistant publishes ``<base>/toast/set``: plain text, or JSON
``{"text": "Groß", "icon": "rolladen_gross", "seconds": 2.5}``. It shows even when the panel
is switched off, since it answers a button just pressed; a new notice replaces the old one.
"""

from __future__ import annotations

import json
from dataclasses import dataclass

from PIL import Image, ImageDraw

from .. import fonts
from .base import RenderContext, ease, hex_rgb

SHOW_S = 2.5
MAX_S = 10.0
FADE_S = 0.25
BACK_DIM = 0.2  # the screen behind keeps this much brightness
ICONS = ("rolladen_gross", "rolladen_klein", "rolladen_beide")


@dataclass
class Toast:
    text: str
    icon: str | None
    start: float
    until: float

    @classmethod
    def parse(cls, payload: str, now: float) -> "Toast | None":
        text, icon, seconds = payload.strip(), None, SHOW_S
        if text.startswith("{"):
            try:
                data = json.loads(text)
            except ValueError:
                return None
            if not isinstance(data, dict):
                return None
            text = str(data.get("text") or "").strip()
            icon = data.get("icon") if data.get("icon") in ICONS else None
            try:
                seconds = max(0.5, min(MAX_S, float(data.get("seconds", SHOW_S))))
            except (TypeError, ValueError):
                seconds = SHOW_S
        if not text and icon is None:
            return None
        return cls(text[:40], icon, now, now + seconds)

    def alpha(self, t: float) -> float:
        if t >= self.until or t < self.start:
            return 0.0
        return ease(min(1.0, (t - self.start) / FADE_S, (self.until - t) / FADE_S))


def _blinds(draw: ImageDraw.ImageDraw, box: tuple[int, int, int, int], which: str, k: int, color) -> None:
    """Two windows side by side, big left and small right; the chosen one(s) lit."""
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    gap = 3 * k
    big_w = (w - gap) * 3 // 5
    small_w = w - gap - big_w
    small_h = h * 3 // 4
    on_big = which in ("rolladen_gross", "rolladen_beide")
    on_small = which in ("rolladen_klein", "rolladen_beide")
    for (wx, wy, ww, wh), on in (((x0, y0, big_w, h), on_big),
                                 ((x0 + big_w + gap, y0, small_w, small_h), on_small)):
        frame = color if on else (70, 70, 70)
        slat = tuple(int(c * 0.55) for c in color) if on else (35, 35, 35)
        draw.rectangle((wx, wy, wx + ww - 1, wy + wh - 1), outline=frame)
        for y in range(wy + 2 * k, wy + wh - k, 2 * k):  # shutter slats
            draw.line((wx + k, y, wx + ww - 1 - k, y), fill=slat, width=k)


def draw(frame: Image.Image, ctx: RenderContext, toast: Toast) -> Image.Image:
    a = toast.alpha(ctx.t)
    if a <= 0:
        return frame
    k, W, H = ctx.scale, ctx.width, ctx.height
    card = Image.blend(frame, Image.new("RGB", frame.size), 1 - BACK_DIM)
    d = ImageDraw.Draw(card)
    color = hex_rgb(ctx.settings.idle.color)
    f = fonts.fit(toast.text, W - 6 * k, int(H * 0.22)) if toast.text else None
    icon_h = int(H * 0.42) if toast.icon else 0
    gap = 6 * k if toast.icon and f else 0
    total = icon_h + gap + (f.cap if f else 0)
    y = (H - total) // 2
    if toast.icon:
        iw = int(W * 0.62)
        _blinds(d, ((W - iw) // 2, y, (W + iw) // 2, y + icon_h), toast.icon, k, color)
        y += icon_h + gap
    if f:
        fonts.draw_centered(d, W, y, toast.text, (245, 245, 245), font=f)
    return card if a >= 1 else Image.blend(frame, card, a)
