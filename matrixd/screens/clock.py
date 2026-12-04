from PIL import Image, ImageDraw

from .. import fonts
from .base import IDLE_FPS, MOTION_FPS, Crossfade, RenderContext, Screen, dim, hex_rgb

WEEKDAYS_DE = ("Mo", "Di", "Mi", "Do", "Fr", "Sa", "So")
SAMPLE = "88:88"  # widest time, so the size never changes during the day
TICK_FADE_S = 0.5  # digits crossfade when the minute changes


def time_font(width: int, max_h: int, k: int = 1, fam: str | None = None) -> tuple[fonts.Font, int]:
    """The biggest clock font for the width, and its digit spacing (tightened if that
    lets a bigger size fit, e.g. bold digits on a 64 px panel)."""
    options = [(fonts.fit(SAMPLE, width - 4 * k, max_h, spacing=s, fam=fam), s) for s in (2 * k, k)]
    return max(options, key=lambda o: (o[0].cap, o[1]))


class ClockScreen(Screen):
    """Large HH:MM in the middle of the panel."""

    def __init__(self) -> None:
        self._fade = Crossfade(TICK_FADE_S)

    def fps(self, ctx: RenderContext) -> float:
        return MOTION_FPS if self._fade.active else IDLE_FPS

    def render(self, ctx: RenderContext) -> Image.Image:
        return self._fade.apply((ctx.now.strftime("%H:%M"), ctx.settings.idle.color, ctx.width), self._draw(ctx), ctx.t)

    def _draw(self, ctx: RenderContext) -> Image.Image:
        img = self.blank(ctx)
        draw = ImageDraw.Draw(img)
        f, sp = time_font(ctx.width, ctx.height // 2, ctx.scale)
        y = (ctx.height - f.cap) // 2
        fonts.draw_centered(draw, ctx.width, y, ctx.now.strftime("%H:%M"), hex_rgb(ctx.settings.idle.color),
                            spacing=sp, font=f)
        return img


class ClockDateScreen(Screen):
    """HH:MM with the German weekday and date underneath."""

    def __init__(self) -> None:
        self._fade = Crossfade(TICK_FADE_S)

    def fps(self, ctx: RenderContext) -> float:
        return MOTION_FPS if self._fade.active else IDLE_FPS

    def render(self, ctx: RenderContext) -> Image.Image:
        return self._fade.apply((ctx.now.strftime("%H:%M %d"), ctx.settings.idle.color, ctx.width), self._draw(ctx), ctx.t)

    def _draw(self, ctx: RenderContext) -> Image.Image:
        img = self.blank(ctx)
        draw = ImageDraw.Draw(img)
        color = hex_rgb(ctx.settings.idle.color)
        k = ctx.scale
        big, sp = time_font(ctx.width, int(ctx.height * 0.4), k)
        date = f"{WEEKDAYS_DE[ctx.now.weekday()]} {ctx.now:%d.%m.}"
        small = fonts.fit("Mo 88.88.", ctx.width - 6 * k, max(6, int(big.cap * 0.4)))
        gap = max(4 * k, big.cap // 4)
        top = (ctx.height - (big.cap + gap + small.cap)) // 2
        fonts.draw_centered(draw, ctx.width, top, ctx.now.strftime("%H:%M"), color, spacing=sp, font=big)
        fonts.draw_centered(draw, ctx.width, top + big.cap + gap, date, dim(color, 0.6, floor=40), font=small)
        return img
