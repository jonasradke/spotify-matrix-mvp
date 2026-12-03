from PIL import Image, ImageDraw

from .. import fonts
from .base import RenderContext, Screen, dim, hex_rgb

WEEKDAYS_DE = ("MO", "DI", "MI", "DO", "FR", "SA", "SO")


class ClockScreen(Screen):
    """Large HH:MM in the middle of the panel."""

    def render(self, ctx: RenderContext) -> Image.Image:
        img = self.blank(ctx)
        draw = ImageDraw.Draw(img)
        color = hex_rgb(ctx.settings.idle.color)
        y = (ctx.height - fonts.HEIGHT * 2) // 2
        fonts.draw_centered(draw, ctx.width, y, ctx.now.strftime("%H:%M"), color, scale=2)
        return img


class ClockDateScreen(Screen):
    """HH:MM with the German weekday and date underneath."""

    def render(self, ctx: RenderContext) -> Image.Image:
        img = self.blank(ctx)
        draw = ImageDraw.Draw(img)
        color = hex_rgb(ctx.settings.idle.color)
        secondary = dim(color, 0.6, floor=40)
        time_h = fonts.HEIGHT * 2
        gap = 6
        top = (ctx.height - (time_h + gap + fonts.HEIGHT)) // 2
        fonts.draw_centered(draw, ctx.width, top, ctx.now.strftime("%H:%M"), color, scale=2)
        date = f"{WEEKDAYS_DE[ctx.now.weekday()]} {ctx.now:%d.%m.}"
        fonts.draw_centered(draw, ctx.width, top + time_h + gap, date, secondary)
        return img
