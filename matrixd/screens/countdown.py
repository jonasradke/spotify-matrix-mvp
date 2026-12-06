"""The next countdown, big: the days left, its name and icon; fireworks on the day itself."""

from __future__ import annotations

from PIL import Image, ImageDraw

from .. import fonts
from ..countdown import upcoming
from .ambient import Fireworks
from .base import Crossfade, RenderContext, Screen, dim, hex_rgb
from .info import ICON, draw_icon
from .text import wrap


class CountdownScreen(Screen):
    def __init__(self) -> None:
        self._fade = Crossfade(0.8)
        self._fireworks = Fireworks(seed=33)

    def _next(self, ctx: RenderContext) -> dict | None:
        items = upcoming(ctx.settings.idle.countdowns, ctx.now.date())
        return items[0] if items else None

    def fps(self, ctx: RenderContext) -> float:
        c = self._next(ctx)
        return 30.0 if (c and c["days"] == 0) or self._fade.active else 4.0

    def render(self, ctx: RenderContext) -> Image.Image:
        c = self._next(ctx)
        if c and c["days"] == 0:
            img = self._fireworks.render(ctx)
            self._draw(ctx, c, img)
            return img
        img = self.blank(ctx)
        self._draw(ctx, c, img)
        return self._fade.apply((str(c), ctx.settings.idle.color, ctx.width), img, ctx.t)

    @staticmethod
    def _draw(ctx: RenderContext, c: dict | None, img: Image.Image) -> None:
        k, W, H = ctx.scale, ctx.width, ctx.height
        draw = ImageDraw.Draw(img)
        color = hex_rgb(ctx.settings.idle.color)
        small = fonts.get(k)
        if c is None:
            for i, line in enumerate(("Kein", "Countdown")):
                fonts.draw_centered(draw, W, H // 2 - small.line_height + i * small.line_height, line, (120, 120, 120),
                                    font=small)
            return
        icon = ICON * k
        name_lines = wrap(c["name"], W - 6 * k, small)[:2]
        if c["days"] == 0:
            big_text, sub = "Heute!", ""
        elif c["days"] == 1:
            big_text, sub = "Morgen", ""
        else:
            big_text, sub = str(c["days"]), "Tage bis" if c["days"] != 1 else "Tag bis"
        big = fonts.fit(big_text, W - 6 * k, int(H * 0.38))
        parts = [icon, big.cap] + ([small.cap] if sub else []) + [small.line_height * len(name_lines) - (small.line_height - small.cap)]
        gaps = 4 * k * (len(parts) - 1)
        y = (H - sum(parts) - gaps) // 2
        draw_icon(draw, (W - icon) // 2, y, c["icon"], k)
        y += icon + 4 * k
        fonts.draw_centered(draw, W, y, big_text, color, font=big)
        y += big.cap + 4 * k
        if sub:
            fonts.draw_centered(draw, W, y, sub, dim(color, 0.55, 40), font=small)
            y += small.cap + 4 * k
        for i, line in enumerate(name_lines):
            fonts.draw_centered(draw, W, y + i * small.line_height, line, (235, 235, 235), font=small)
