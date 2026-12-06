"""Today's music: how long, the top artist and song, and a bar per day of the last week."""

from __future__ import annotations

from PIL import Image, ImageDraw

from .. import fonts
from ..stats import duration_text
from .base import Crossfade, RenderContext, Screen, dim, hex_rgb
from .now_playing import _clip

WEEKDAYS = ("M", "D", "M", "D", "F", "S", "S")


class StatsScreen(Screen):
    def __init__(self) -> None:
        self._fade = Crossfade(0.8)

    def fps(self, ctx: RenderContext) -> float:
        return 30.0 if self._fade.active else 2.0

    def render(self, ctx: RenderContext) -> Image.Image:
        st = ctx.state.stats
        s = st.summary(ctx.now.date()) if st is not None else None
        img = self._draw(ctx, s)
        key = (str(s), ctx.settings.idle.color, ctx.width)
        return self._fade.apply(key, img, ctx.t)

    @staticmethod
    def _draw(ctx: RenderContext, s: dict | None) -> Image.Image:
        k, W, H = ctx.scale, ctx.width, ctx.height
        img = Image.new("RGB", (W, H))
        draw = ImageDraw.Draw(img)
        color = hex_rgb(ctx.settings.idle.color)
        small = fonts.get(1) if k == 1 else fonts.get(k)
        pad = 3 * k
        y = pad
        fonts.draw_text(draw, (pad, y), "Heute gehört", dim(color, 0.6, 40), font=small)
        y += small.line_height + k
        minutes = s["minutes"] if s else 0
        big_text = duration_text(minutes) if minutes else "Noch nichts"
        big = fonts.fit(big_text, W - 2 * pad, int(H * 0.2))
        fonts.draw_text(draw, (pad, y), big_text, color if minutes else (120, 120, 120), font=big)
        y += big.cap + 4 * k
        if s and s["top_artist"]:
            fonts.draw_text(draw, (pad, y), _clip(s["top_artist"], W - 2 * pad, small), (235, 235, 235), font=small)
            y += small.line_height
        label = fonts.get(1)
        bottom = H - pad - label.cap - 2 * k
        if s and s["top_track"] and bottom - (y + small.line_height) >= int(H * 0.2):  # only with room for the bars
            fonts.draw_text(draw, (pad, y), _clip(s["top_track"]["track"], W - 2 * pad, small), (150, 150, 150),
                            font=small)
            y += small.line_height
        # the week as bars, today in full colour
        week = s["week"] if s else []
        if week:
            top = max(y + 2 * k, bottom - int(H * 0.3))
            most = max(1, max(d["minutes"] for d in week))
            slot = (W - 2 * pad) // 7
            bar = max(k, slot - 3 * k)
            from datetime import date
            for i, d in enumerate(week):
                x = pad + i * slot + (slot - bar) // 2
                h = round((top - bottom) * -d["minutes"] / most)
                last = i == len(week) - 1
                fill = color if last else dim(color, 0.35, 20)
                if d["minutes"]:
                    draw.rectangle((x, bottom - max(k, h), x + bar - 1, bottom - 1), fill=fill)
                else:
                    draw.rectangle((x, bottom - k, x + bar - 1, bottom - 1), fill=(40, 40, 40))
                wd = WEEKDAYS[date.fromisoformat(d["date"]).weekday()]
                tw = fonts.text_width(wd, font=label)
                fonts.draw_text(draw, (x + (bar - tw) // 2, bottom + 2 * k), wd,
                                (200, 200, 200) if last else (100, 100, 100), font=label)
        return img
