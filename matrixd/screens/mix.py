"""Idle mode "mix" (Abwechselnd): the chosen screens take turns, a few minutes each."""

from __future__ import annotations

import dataclasses

from PIL import Image

from ..countdown import upcoming
from .base import RenderContext, Screen, ease

FADE_S = 1.5

# mix item -> (screen key, idle settings it needs)
ITEMS = {
    "info": ("clock_info", {}),
    "digits": ("clock", {"clock": "digits"}),
    "words": ("clock", {"clock": "words"}),
    "analog": ("clock", {"clock": "analog"}),
    "binary": ("clock", {"clock": "binary"}),
    "scene": ("clock", {"clock": "scene"}),
    "ambient": ("ambient", {}),
    "pet": ("pet", {}),
    "stats": ("stats", {}),
    "countdown": ("countdown", {}),
}


class MixScreen(Screen):
    def __init__(self, screens: dict[str, Screen]) -> None:
        self.screens = screens  # the other screens (shared: they keep their animation state)
        self._shown: str | None = None
        self._prev_frame: Image.Image | None = None
        self._since = 0.0
        self._last_frame: Image.Image | None = None

    @staticmethod
    def items(ctx: RenderContext) -> list[str]:
        idle = ctx.settings.idle
        out = [i for i in idle.mix if i in ITEMS]
        if not upcoming(idle.countdowns, ctx.now.date()):
            out = [i for i in out if i != "countdown"]  # nothing to count down to
        return out or ["digits"]

    def current(self, ctx: RenderContext) -> str:
        items = self.items(ctx)
        period = ctx.settings.idle.mix_minutes * 60
        return items[int(ctx.now.timestamp() // period) % len(items)]

    def _ctx(self, ctx: RenderContext, item: str) -> tuple[Screen, RenderContext]:
        key, idle = ITEMS[item]
        settings = ctx.settings
        if idle:
            settings = dataclasses.replace(settings, idle=dataclasses.replace(settings.idle, **idle))
        return self.screens[key], dataclasses.replace(ctx, settings=settings)

    def fps(self, ctx: RenderContext) -> float:
        if self._prev_frame is not None:
            return 30.0
        screen, sub = self._ctx(ctx, self.current(ctx))
        return screen.fps(sub)

    def render(self, ctx: RenderContext) -> Image.Image:
        item = self.current(ctx)
        if item != self._shown:
            self._prev_frame = self._last_frame if self._shown is not None else None
            self._shown, self._since = item, ctx.t
        screen, sub = self._ctx(ctx, item)
        frame = screen.render(sub)
        if self._prev_frame is not None:
            a = (ctx.t - self._since) / FADE_S
            if a >= 1 or self._prev_frame.size != frame.size:
                self._prev_frame = None
            else:
                frame = Image.blend(self._prev_frame, frame, ease(a))
        self._last_frame = frame
        return frame
