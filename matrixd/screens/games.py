"""Draws the game being played (matrixd/games.py) on the panel."""

from __future__ import annotations

import math

from PIL import Image, ImageDraw

from .. import fonts
from ..games import COLORS, Snake, Tetris, _SHAPES
from .base import RenderContext, Screen, dim, hex_rgb


def _shade(c, f):
    return tuple(max(0, min(255, int(v * f))) for v in c)


class GameScreen(Screen):
    def fps(self, ctx: RenderContext) -> float:
        return 30.0

    def render(self, ctx: RenderContext) -> Image.Image:
        arcade = ctx.state.game
        img = self.blank(ctx)
        if arcade is None or arcade.game is None:
            return img
        arcade.update(ctx.t)
        g = arcade.game
        if isinstance(g, Snake):
            self._snake(ctx, img, g, arcade)
        elif isinstance(g, Tetris):
            self._tetris(ctx, img, g, arcade)
        if g.over:
            self._over(ctx, img, g.score, arcade.new_high)
        return img

    # --- snake --------------------------------------------------------------------------------

    def _snake(self, ctx: RenderContext, img: Image.Image, g: Snake, arcade) -> None:
        k, W, H = ctx.scale, ctx.width, ctx.height
        cell = W // g.W
        top = H - g.H * cell
        draw = ImageDraw.Draw(img)
        f = fonts.get(1) if k == 1 else fonts.get(k)
        ty = (top - f.cap) // 2
        fonts.draw_text(draw, (2 * k, ty), str(g.score), (240, 240, 240), font=f)
        hi = f"HI {max(g.score, int(arcade.high.get('snake', 0)))}"
        fonts.draw_text(draw, (W - fonts.text_width(hi, font=f) - 2 * k, ty), hi, (110, 110, 110), font=f)
        draw.rectangle((0, top, W - 1, H - 1), fill=(14, 16, 22))
        color = hex_rgb(ctx.settings.idle.color)
        n = len(g.body)
        glow = max(0.0, 1 - (g.t - g.eaten_at) * 3)  # a flash along the body after eating
        for i, (x, y) in enumerate(g.body):
            q = i / max(1, n - 1)  # 0 tail .. 1 head
            c = _shade(color, 0.35 + 0.65 * q)
            if glow:
                c = tuple(int(v + (255 - v) * glow * q * 0.6) for v in c)
            x0, y0 = x * cell, top + y * cell
            draw.rectangle((x0, y0, x0 + cell - 1, y0 + cell - 1), fill=c)
        hx, hy = g.body[-1]
        if cell >= 4:  # eyes on a 128 px panel
            ex, ey = g.dir
            for side in (-1, 1):
                px = hx * cell + cell // 2 + (ey * side * cell // 4) + ex
                py = top + hy * cell + cell // 2 + (ex * side * cell // 4) + ey
                draw.point((px, py), fill=(0, 0, 0))
        fx, fy = g.fruit
        pulse = 0.75 + 0.25 * math.sin(ctx.t * 6)
        draw.rectangle((fx * cell, top + fy * cell, fx * cell + cell - 1, top + fy * cell + cell - 1),
                       fill=_shade((255, 60, 70), pulse))
        if g.bonus:
            bx, by = g.bonus
            if g.bonus_left > 2 or int(ctx.t * 8) % 2:
                draw.rectangle((bx * cell, top + by * cell, bx * cell + cell - 1, top + by * cell + cell - 1),
                               fill=(255, 210, 40))

    # --- tetris -------------------------------------------------------------------------------

    def _tetris(self, ctx: RenderContext, img: Image.Image, g: Tetris, arcade) -> None:
        k, W, H = ctx.scale, ctx.width, ctx.height
        cell = (H - 4 * k) // g.H
        bx, by = 2 * k, (H - cell * g.H) // 2
        draw = ImageDraw.Draw(img)
        draw.rectangle((bx - 1, by - 1, bx + cell * g.W, by + cell * g.H), outline=(60, 60, 70), fill=(10, 10, 14))

        def block(x: int, y: int, color, ghost: bool = False) -> None:
            x0, y0 = bx + x * cell, by + y * cell
            if ghost:
                draw.rectangle((x0, y0, x0 + cell - 1, y0 + cell - 1), outline=_shade(color, 0.35))
                return
            draw.rectangle((x0, y0, x0 + cell - 1, y0 + cell - 1), fill=color)
            if cell >= 3:
                draw.line((x0, y0, x0 + cell - 2, y0), fill=_shade(color, 1.35))
                draw.line((x0 + cell - 1, y0 + 1, x0 + cell - 1, y0 + cell - 1), fill=_shade(color, 0.6))

        flash = int(ctx.t * 12) % 2
        for y, row in enumerate(g.board):
            for x, p in enumerate(row):
                if p:
                    c = (255, 255, 255) if y in g.clearing and flash else COLORS[p]
                    block(x, y, c)
        if g.cells and not g.over:
            for x, y in g.ghost():
                if y >= 0:
                    block(x, y, COLORS[g.piece], ghost=True)
            for x, y in g.blocks():
                if y >= 0:
                    block(x, y, COLORS[g.piece])
        # side panel: next piece, score, level
        px = bx + cell * g.W + 3 * k
        pw = W - px - k
        f = fonts.get(1) if k == 1 else fonts.get(k)
        y = by
        fonts.draw_text(draw, (px, y), "NEXT", (110, 110, 110), font=f)
        y += f.line_height
        nc = max(2, cell - k)
        shape = _SHAPES[g.next]
        sw = (max(c[0] for c in shape) + 1) * nc
        for cx, cy in shape:
            x0, y0 = px + (pw - sw) // 2 + cx * nc, y + cy * nc
            draw.rectangle((x0, y0, x0 + nc - 1, y0 + nc - 1), fill=COLORS[g.next])
        y += 2 * nc + 4 * k
        score = str(g.score)
        sf = fonts.fit(score, pw, f.cap)
        fonts.draw_text(draw, (px, y), score, (240, 240, 240), font=sf)
        y += f.line_height
        fonts.draw_text(draw, (px, y), f"L{g.level}", hex_rgb(ctx.settings.idle.color), font=f)
        y += f.line_height
        hi = str(max(g.score, int(arcade.high.get("tetris", 0))))
        fonts.draw_text(draw, (px, H - by - f.cap - f.line_height), "HI", (90, 90, 90), font=f)
        fonts.draw_text(draw, (px, H - by - f.cap), hi, (110, 110, 110), font=fonts.fit(hi, pw, f.cap))

    # --- game over ----------------------------------------------------------------------------

    @staticmethod
    def _over(ctx: RenderContext, img: Image.Image, score: int, new_high: bool) -> None:
        k, W, H = ctx.scale, ctx.width, ctx.height
        dark = Image.new("RGB", img.size)
        img.paste(Image.blend(img, dark, 0.85))
        draw = ImageDraw.Draw(img)
        f = fonts.get(k)
        big = fonts.fit(str(score), W - 8 * k, int(H * 0.25))
        lines = [("Game Over", f, (240, 240, 240)), (str(score), big, hex_rgb(ctx.settings.idle.color)),
                 ("Rekord!" if new_high else "A: nochmal", fonts.get(1) if k == 1 else f,
                  (255, 210, 40) if new_high else (140, 140, 140))]
        total = sum(x[1].cap for x in lines) + 2 * 5 * k
        y = (H - total) // 2
        for text, font, color in lines:
            fonts.draw_centered(draw, W, y, text, color, font=font)
            y += font.cap + 5 * k
