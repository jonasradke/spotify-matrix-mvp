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


class HelloScreen(Screen):
    """After every start: the logo's dots light up one by one, then the web address
    (scrolling if it is wider than the panel), so anyone knows where to go."""

    ORDER = (0, 1, 2, 5, 8, 7, 6, 3, 4)  # around the edge, centre last

    def render(self, ctx: RenderContext) -> Image.Image:
        img = self.blank(ctx)
        draw = ImageDraw.Draw(img)
        k = ctx.scale
        t = ctx.t - ctx.state.hello_from  # seconds since the screen began
        dot, gap = 6 * k, 3 * k
        size = 3 * dot + 2 * gap
        x0, y0 = (ctx.width - size) // 2, 8 * k
        lit = int(t / 0.12)
        for n, i in enumerate(self.ORDER):
            r, c = divmod(i, 3)
            x, y = x0 + c * (dot + gap), y0 + r * (dot + gap)
            on = n < lit
            draw.rectangle((x, y, x + dot - 1, y + dot - 1), fill=GREEN if on else (24, 24, 24))
        if t < 1.3:
            return img
        text = ctx.state.web_host.upper()
        y = y0 + size + 10 * k
        w = fonts.text_width(text, scale=k)
        name, dot_, rest = text.partition(".")
        lines = [name, dot_ + rest] if rest else [text]
        if w <= ctx.width - 4 * k:
            fonts.draw_centered(draw, ctx.width, y, text, WHITE, scale=k)
        elif len(lines) == 2 and all(fonts.text_width(l, scale=k) <= ctx.width - 4 * k for l in lines):
            y -= 3 * k  # e.g. MATRIX / .LOCAL
            fonts.draw_centered(draw, ctx.width, y, lines[0], WHITE, scale=k)
            fonts.draw_centered(draw, ctx.width, y + (fonts.HEIGHT + 3) * k, lines[1], GREY, scale=k)
        else:
            loop = w + 16 * k
            x = ctx.width - int((t - 1.3) * 18 * k) % (loop + ctx.width)
            fonts.draw_text(draw, (x, y), text, WHITE, scale=k)
        return img


class TestPatternScreen(Screen):
    """For finding panel faults: in each panel its number, and in each half (the upper
    half runs on the R1/G1/B1 data lines, the lower half on R2/G2/B2) blocks of pure red,
    green, blue and the logo green. Ghosts or wrong colours then point at one panel, one
    cable or one data line."""

    COLORS = ((255, 0, 0), (0, 255, 0), (0, 0, 255), GREEN)

    def render(self, ctx: RenderContext) -> Image.Image:
        img = self.blank(ctx)
        draw = ImageDraw.Draw(img)
        m = ctx.settings.matrix
        pw, ph = m.cols, m.rows
        n = 0
        for py in range(0, ctx.height, ph):
            for px in range(0, ctx.width, pw):
                n += 1
                draw.rectangle((px, py, px + pw - 1, py + ph - 1), outline=(40, 40, 40))
                fonts.draw_text(draw, (px + 2, py + 2), str(n), WHITE, scale=1)
                block = max(4, pw // 7)
                gap = max(2, block // 2)
                total = 4 * block + 3 * gap
                x0 = px + (pw - total) // 2
                for half in (0, 1):
                    y = py + half * ph // 2 + (ph // 2 - block) // 2 + (3 if half == 0 else 0)
                    for i, c in enumerate(self.COLORS):
                        x = x0 + i * (block + gap)
                        draw.rectangle((x, y, x + block - 1, y + block - 1), fill=c)
        return img
