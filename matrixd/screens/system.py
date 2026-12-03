"""System screens: the pairing code for the first setup, and 'update running'."""

from PIL import Image, ImageDraw

from .. import fonts
from .base import RenderContext, Screen

WHITE = (255, 255, 255)
GREEN = (30, 215, 96)
GREY = (120, 120, 120)


class SetupScreen(Screen):
    """Shows the 6-digit pairing code in two rows of three digits."""

    def render(self, ctx: RenderContext) -> Image.Image:
        img = self.blank(ctx)
        draw = ImageDraw.Draw(img)
        k = ctx.scale
        code = ctx.state.pairing_code or "------"
        big = 2 * k
        digit_h = fonts.HEIGHT * big
        gap = 4 * k
        label_h = fonts.HEIGHT * k
        total = label_h + gap + digit_h * 2 + gap
        y = max(0, (ctx.height - total) // 2)
        fonts.draw_centered(draw, ctx.width, y, "CODE", GREY, scale=k)
        y += label_h + gap
        fonts.draw_centered(draw, ctx.width, y, code[:3], GREEN, scale=big, spacing=2)
        y += digit_h + gap
        fonts.draw_centered(draw, ctx.width, y, code[3:], GREEN, scale=big, spacing=2)
        return img


class UpdatingScreen(Screen):
    """'UPDATE' with a running dot, shown while an update installs."""

    def render(self, ctx: RenderContext) -> Image.Image:
        img = self.blank(ctx)
        draw = ImageDraw.Draw(img)
        k = ctx.scale
        y = (ctx.height - fonts.HEIGHT * k) // 2 - 3 * k
        fonts.draw_centered(draw, ctx.width, y, "UPDATE", WHITE, scale=k)
        dots = 5
        size, step = 2 * k, 5 * k
        x0 = (ctx.width - (dots * step - (step - size))) // 2
        top = y + fonts.HEIGHT * k + 5 * k
        lit = int(ctx.t * 4) % dots
        for i in range(dots):
            x = x0 + i * step
            draw.rectangle((x, top, x + size - 1, top + size - 1), fill=GREEN if i == lit else (40, 40, 40))
        return img
