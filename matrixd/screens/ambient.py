"""Ambient idle screen (idle mode "ambient"): slow generative patterns instead of a dark panel.

Styles (setting idle.ambient):
  lava   soft blobs that merge and part, in the clock colour, hue drifting slowly
  stars  flying through a star field
  life   Conway's Game of Life; new soup is dropped in when it settles down
Everything is drawn with Pillow on a small canvas and scaled up, so it is cheap on a Pi.
"""

from __future__ import annotations

import colorsys
import math
import random

from PIL import Image, ImageDraw, ImageFilter

from .base import RenderContext, Screen, hex_rgb


class AmbientScreen(Screen):
    def __init__(self) -> None:
        self.styles = {"lava": Lava(), "stars": Stars(), "life": Life()}

    def _style(self, ctx: RenderContext):
        return self.styles.get(ctx.settings.idle.ambient, self.styles["lava"])

    def fps(self, ctx: RenderContext) -> float:
        return self._style(ctx).FPS

    def render(self, ctx: RenderContext) -> Image.Image:
        return self._style(ctx).render(ctx)


def _hue_shift(rgb: tuple[int, int, int], shift: float) -> tuple[float, float, float]:
    h, l, s = colorsys.rgb_to_hls(*(c / 255 for c in rgb))
    return colorsys.hls_to_rgb((h + shift) % 1.0, min(0.55, max(0.4, l)), max(s, 0.6))


class Lava:
    """Metaballs: blobs drawn on a 32 px canvas, blurred, thresholded softly and coloured."""

    FPS = 20.0
    CANVAS = 32
    SPEED = 0.10

    def __init__(self, seed: int = 7) -> None:
        rnd = random.Random(seed)
        self.blobs = [(rnd.uniform(0.5, 1.3), rnd.uniform(0.5, 1.3), rnd.uniform(0, 6.3), rnd.uniform(0, 6.3),
                       rnd.uniform(0.09, 0.16)) for _ in range(8)]
        self._lut_key = None
        self._lut: list[list[int]] = []

    def _luts(self, color: tuple[int, int, int], t: float) -> list[list[int]]:
        shift = 0.08 * math.sin(t / 95)  # the hue wanders slowly
        key = (color, round(shift, 3))
        if key != self._lut_key:
            base = _hue_shift(color, shift)
            deep = _hue_shift(color, shift - 0.12)
            luts: list[list[int]] = [[], [], []]
            for v in range(256):
                edge = min(1.0, max(0.0, (v - 70) / 70))
                edge = edge * edge * (3 - 2 * edge)
                core = min(1.0, max(0.0, (v - 170) / 85))
                for i in range(3):
                    c = 0.06 * deep[i] + edge * (base[i] - 0.06 * deep[i]) + core * 0.35 * (1 - base[i])
                    luts[i].append(int(255 * max(0.0, min(1.0, c))))
            self._lut_key, self._lut = key, luts
        return self._lut

    def render(self, ctx: RenderContext) -> Image.Image:
        n = self.CANVAS
        field = Image.new("L", (n, n))
        draw = ImageDraw.Draw(field)
        t = ctx.t * self.SPEED
        for a, b, pa, pb, r in self.blobs:
            x = (0.5 + 0.36 * math.sin(a * t + pa)) * n
            y = (0.5 + 0.38 * math.sin(b * t * 0.8 + pb)) * n
            rr = r * n * (1 + 0.15 * math.sin(t * 1.7 + pa))
            draw.ellipse((x - rr, y - rr, x + rr, y + rr), fill=255)
        field = field.filter(ImageFilter.GaussianBlur(n * 0.09))
        luts = self._luts(hex_rgb(ctx.settings.idle.color), ctx.t)
        img = Image.merge("RGB", [field.point(l) for l in luts])
        return img.resize((ctx.width, ctx.height), Image.Resampling.BICUBIC)


class Stars:
    """A slow flight through a star field, with short trails for the near stars."""

    FPS = 30.0
    COUNT = 140
    SPEED = 0.16  # depth units per second

    def __init__(self, seed: int = 3) -> None:
        self.rnd = random.Random(seed)
        self.stars = [self._new(self.rnd.uniform(0.05, 1.0)) for _ in range(self.COUNT)]
        self._last: float | None = None

    def _new(self, z: float = 1.0) -> list[float]:
        tint = self.rnd.random() < 0.2  # some stars take the clock colour
        return [self.rnd.uniform(-1, 1), self.rnd.uniform(-1, 1), z, 1.0 if tint else 0.0]

    def render(self, ctx: RenderContext) -> Image.Image:
        W, H = ctx.width, ctx.height
        dt = 0.0 if self._last is None or ctx.t - self._last > 1 else ctx.t - self._last
        self._last = ctx.t
        img = Image.new("RGB", (W, H))
        draw = ImageDraw.Draw(img)
        cx, cy = W / 2, H / 2
        tint = hex_rgb(ctx.settings.idle.color)
        k = ctx.scale
        for s in self.stars:
            z_old = s[2]
            s[2] -= self.SPEED * dt
            x, y, z = s[0], s[1], s[2]
            px, py = cx + x / max(z, 0.01) * cx, cy + y / max(z, 0.01) * cy
            if z <= 0.02 or not (0 <= px < W and 0 <= py < H):
                s[:] = self._new()
                continue
            lum = 0.3 + 0.7 * (1 - z) ** 1.2
            base = tint if s[3] else (220, 230, 255)
            color = tuple(int(c * lum) for c in base)
            ox, oy = cx + x / z_old * cx, cy + y / z_old * cy
            width = k if z < 0.35 else 1
            if dt and (abs(px - ox) + abs(py - oy)) > 1:
                draw.line((ox, oy, px, py), fill=color, width=width)
            else:
                ix, iy = int(px), int(py)
                draw.rectangle((ix, iy, ix + width - 1, iy + width - 1), fill=color)
        return img


class Life:
    """Game of Life on a 64x64 torus, 5 generations a second, blended between generations."""

    FPS = 20.0
    SIZE = 64
    STEP_S = 0.2

    def __init__(self, seed: int = 11) -> None:
        self.rnd = random.Random(seed)
        self.cells: dict[tuple[int, int], int] = {}  # cell -> age in generations
        self.history: list[int] = []
        self._gen_t: float | None = None
        self._prev: Image.Image | None = None
        self._cur: Image.Image | None = None
        self._color = None
        self._soup(0, 0, self.SIZE, 0.32)

    def _soup(self, x0: int, y0: int, size: int, density: float) -> None:
        n = self.SIZE
        for y in range(y0, y0 + size):
            for x in range(x0, x0 + size):
                if self.rnd.random() < density:
                    self.cells[(x % n, y % n)] = 0

    def step(self) -> None:
        n = self.SIZE
        counts: dict[tuple[int, int], int] = {}
        for (x, y) in self.cells:
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    if dx or dy:
                        c = ((x + dx) % n, (y + dy) % n)
                        counts[c] = counts.get(c, 0) + 1
        nxt = {}
        for c, k in counts.items():
            if k == 3 or (k == 2 and c in self.cells):
                nxt[c] = self.cells.get(c, -1) + 1
        self.cells = nxt
        # settled (still lifes, blinkers) or nearly empty: drop in some fresh soup
        self.history = (self.history + [len(nxt)])[-40:]
        if len(nxt) < 40 or (len(self.history) == 40 and max(self.history) - min(self.history) <= 4):
            q = self.rnd.randrange(n)
            self._soup(q, self.rnd.randrange(n), 20, 0.4)
            self.history = []

    def _image(self, color: tuple[int, int, int]) -> Image.Image:
        img = Image.new("RGB", (self.SIZE, self.SIZE))
        px = img.load()
        for (x, y), age in self.cells.items():
            if age <= 0:
                px[x, y] = tuple(min(255, c + 90) for c in color)  # just born: bright
            else:
                f = max(0.35, 1 - age / 25)
                px[x, y] = tuple(int(c * f) for c in color)
        return img

    def render(self, ctx: RenderContext) -> Image.Image:
        color = hex_rgb(ctx.settings.idle.color)
        if self._gen_t is None or ctx.t - self._gen_t > 2 or color != self._color:
            self._gen_t, self._color = ctx.t, color
            self._prev = self._cur = self._image(color)
        while ctx.t - self._gen_t >= self.STEP_S:
            self._gen_t += self.STEP_S
            self.step()
            self._prev, self._cur = self._cur, self._image(color)
        a = (ctx.t - self._gen_t) / self.STEP_S
        frame = Image.blend(self._prev, self._cur, min(1.0, a * 2))  # quick fade, then hold
        return frame.resize((ctx.width, ctx.height), Image.Resampling.NEAREST)
