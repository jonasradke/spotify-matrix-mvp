"""Ambient idle screen (idle mode "ambient"): slow generative patterns instead of a dark panel.

Styles (setting idle.ambient):
  lava   soft blobs that merge and part, in the clock colour, hue drifting slowly
  stars  flying through a star field
  life   Conway's Game of Life; new soup is dropped in when it settles down
  fire, aurora, plasma, fireworks, aquarium, code (falling characters)
  shuffle  a different one every 10 minutes
Everything is drawn with Pillow on a small canvas and scaled up, so it is cheap on a Pi.
"""

from __future__ import annotations

import colorsys
import math
import random

import numpy as np

from PIL import Image, ImageDraw, ImageFilter

from .base import RenderContext, Screen, hex_rgb


SHUFFLE_S = 10 * 60  # "shuffle" shows each pattern this long
SHUFFLE_FADE_S = 2.0


class AmbientScreen(Screen):
    def __init__(self) -> None:
        self.styles = {"lava": Lava(), "stars": Stars(), "life": Life(), "fire": Fire(), "aurora": Aurora(),
                       "plasma": Plasma(), "fireworks": Fireworks(), "aquarium": Aquarium(), "code": Code()}

    def shuffled(self, t: float, offset: int = 0) -> str:
        names = list(self.styles)
        return names[(int(t // SHUFFLE_S) + offset) % len(names)]

    def _style(self, ctx: RenderContext):
        name = ctx.settings.idle.ambient
        if name == "shuffle":
            name = self.shuffled(ctx.t)
        return self.styles.get(name, self.styles["lava"])

    def fps(self, ctx: RenderContext) -> float:
        return self._style(ctx).FPS

    def render(self, ctx: RenderContext) -> Image.Image:
        img = self._style(ctx).render(ctx)
        if ctx.settings.idle.ambient == "shuffle":
            into = ctx.t % SHUFFLE_S
            if into < SHUFFLE_FADE_S:  # the new pattern fades in over the old one
                old = self.styles[self.shuffled(ctx.t, -1)].render(ctx)
                img = Image.blend(old, img, into / SHUFFLE_FADE_S)
        return img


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


# --- more styles ----------------------------------------------------------------------------


def _palette(stops: list[tuple[float, tuple[int, int, int]]]) -> list[list[int]]:
    """Three 256-entry LUTs from colour stops (position 0..1, rgb)."""
    luts: list[list[int]] = [[], [], []]
    for v in range(256):
        x = v / 255
        for (p0, c0), (p1, c1) in zip(stops, stops[1:]):
            if x <= p1:
                q = (x - p0) / max(1e-6, p1 - p0)
                break
        else:
            (p0, c0), (p1, c1), q = stops[-2], stops[-1], 1.0
        for i in range(3):
            luts[i].append(int(c0[i] + (c1[i] - c0[i]) * q))
    return luts


def _noise(rng, n: int, blur: float) -> np.ndarray:
    """Smooth tileable noise, 0..1 (random values blurred on a wrapped canvas)."""
    raw = Image.fromarray((rng.random((n, n)) * 255).astype(np.uint8))
    tiled = Image.new("L", (3 * n, 3 * n))
    for i in range(3):
        for j in range(3):
            tiled.paste(raw, (i * n, j * n))
    a = np.asarray(tiled.filter(ImageFilter.GaussianBlur(blur)).crop((n, n, 2 * n, 2 * n)), dtype=np.float32)
    return (a - a.min()) / max(1.0, a.max() - a.min())


class Fire:
    """Flames licking up from the bottom: two layers of noise rise through a heat gradient."""

    FPS = 24.0
    N = 64

    def __init__(self, seed: int = 5) -> None:
        rng = np.random.default_rng(seed)
        self.coarse = _noise(rng, self.N, 3.0)
        self.fine = _noise(rng, self.N, 1.2)
        lut = _palette([(0, (0, 0, 0)), (0.12, (40, 2, 0)), (0.3, (150, 20, 0)), (0.5, (235, 80, 0)),
                        (0.7, (255, 160, 20)), (0.88, (255, 225, 110)), (1, (255, 250, 220))])
        self.lut = np.array(lut, dtype=np.uint8).T  # 256 x 3
        y = np.arange(self.N, dtype=np.float32)[:, None] / (self.N - 1)
        x = np.arange(self.N, dtype=np.float32)[None, :]
        edge = np.clip(np.minimum(x, self.N - 1 - x) / 10, 0, 1)
        self.grad = (y ** 1.6) * (0.75 + 0.25 * edge)  # hot at the bottom, a little cooler at the sides
        self.rows = np.arange(self.N)[:, None]
        self.cols = np.arange(self.N)[None, :]

    def render(self, ctx: RenderContext) -> Image.Image:
        n, t = self.N, ctx.t
        sway = (3 * np.sin(self.rows / 9 + t * 1.3)).astype(int)  # the flames lean in a gentle draught
        c = self.coarse[(self.rows // 2 + int(t * 14)) % n, (self.cols + sway) % n]
        f = self.fine[((self.rows * 2) // 3 + int(t * 30)) % n, (self.cols - sway + 7) % n]
        heat = self.grad * 1.62 - (0.62 * c + 0.38 * f) * 0.95
        flicker = 1 + 0.06 * math.sin(t * 9.1) * math.sin(t * 5.3)
        v = (np.clip(heat * flicker, 0, 1) * 255).astype(np.uint8)
        img = Image.fromarray(self.lut[v], "RGB")
        return img.resize((ctx.width, ctx.height), Image.Resampling.BICUBIC if ctx.scale > 1 else Image.Resampling.NEAREST)


_GRID = np.mgrid[0:32, 0:32].astype(np.float32) / 32  # (y, x), 0..1


class Plasma:
    """Interfering sine waves, slowly moving, in shades of the clock colour."""

    FPS = 20.0

    def __init__(self) -> None:
        self._lut_key = None
        self._lut = np.zeros((256, 3), dtype=np.uint8)

    def render(self, ctx: RenderContext) -> Image.Image:
        y, x = _GRID
        t = ctx.t * 0.35
        v = (np.sin(x * 7 + t) + np.sin((y * 5 + x * 3) + t * 1.3)
             + np.sin(np.hypot(x - 0.5 - 0.3 * math.sin(t * 0.4), y - 0.5 - 0.3 * math.cos(t * 0.3)) * 11 - t * 1.7)
             + np.sin(np.hypot(x - 0.5, y - 0.5 + 0.4 * math.sin(t * 0.2)) * 7 + t))
        field = ((v + 4) / 8 * 255).astype(np.uint8)
        color = hex_rgb(ctx.settings.idle.color)
        shift = round((ctx.t / 40) % 1.0, 2)  # the palette turns slowly
        if (color, shift) != self._lut_key:
            a = _hue_shift(color, 0)
            b = _hue_shift(color, 0.33)
            c = _hue_shift(color, -0.2)
            stops = [(0, (0, 0, 0)), (0.3, tuple(int(q * 120) for q in c)), (0.55, tuple(int(q * 255) for q in a)),
                     (0.75, tuple(int(q * 200) for q in b)), (1, (0, 0, 0))]
            lut = np.array(_palette(stops), dtype=np.uint8).T
            self._lut = np.roll(lut, -int(shift * 256), axis=0)
            self._lut_key = (color, shift)
        img = Image.fromarray(self._lut[field], "RGB")
        return img.resize((ctx.width, ctx.height), Image.Resampling.BICUBIC)


class Aurora:
    """Northern lights: soft curtains of green and violet waving over a starry sky."""

    FPS = 20.0

    def __init__(self, seed: int = 9) -> None:
        rnd = random.Random(seed)
        self.stars = [(rnd.randrange(64), rnd.randrange(64), rnd.uniform(0, 6.3)) for _ in range(30)]
        self.green = np.array(_palette([(0, (0, 0, 0)), (0.35, (0, 40, 30)), (0.6, (20, 200, 110)),
                                        (0.8, (80, 255, 170)), (1, (200, 255, 230))]), dtype=np.float32).T
        self.violet = np.array(_palette([(0, (0, 0, 0)), (0.5, (40, 10, 80)), (1, (160, 60, 220))]),
                               dtype=np.float32).T

    def render(self, ctx: RenderContext) -> Image.Image:
        y, x = _GRID
        xs = x[0]
        t = ctx.t * 0.18
        band = 0.45 + 0.18 * np.sin(xs * 6.7 + t) + 0.08 * np.sin(xs * 17 - t * 1.7)  # bottom edge per column
        glow = 0.55 + 0.45 * np.sin(xs * 11.8 - t * 2.1) * np.sin(xs * 3.5 + t * 0.6)
        length = 0.38 + 0.1 * np.sin(xs * 5.4 + t * 1.3)
        d = (band[None, :] - y) / length[None, :]  # 0 at the hem, 1 at the top of the curtain
        inside = (d >= 0) & (d <= 1)
        dc = np.clip(d, 0, 1)
        curtain = np.where(inside, np.sqrt(1 - dc) * (1 - dc * 0.6) * glow[None, :], 0)
        curtain = np.where((d < 0) & (d > -0.08), glow[None, :] * (1 + d / 0.08), curtain)
        top = np.where(inside, dc * glow[None, :] * 0.9, 0)
        g = Image.fromarray((np.clip(curtain, 0, 1) * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(0.8))
        v = Image.fromarray((np.clip(top, 0, 1) * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(1.2))
        rgb = self.green[np.asarray(g)] + self.violet[np.asarray(v)]
        img = Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8), "RGB")
        img = img.resize((ctx.width, ctx.height), Image.Resampling.BICUBIC)
        px = img.load()
        k = ctx.scale
        for sx, sy, ph in self.stars:
            val = int(90 + 70 * math.sin(ctx.t * 0.9 + ph))
            if sum(px[sx * k, sy * k]) < 120:
                px[sx * k, sy * k] = (val, val, min(255, val + 20))
        return img


class Fireworks:
    """Rockets rise and burst into sparks that fall and fade, with a glow in the sky."""

    FPS = 30.0
    GRAVITY = 18.0

    def __init__(self, seed: int = 21) -> None:
        self.rnd = random.Random(seed)
        self.rockets: list[list[float]] = []  # x, y, vy, hue, fuse
        self.sparks: list[list[float]] = []  # x, y, vx, vy, life, hue, max_life
        self._last: float | None = None
        self._next = 0.0
        self.flash = 0.0

    def _launch(self) -> None:
        r = self.rnd
        self.rockets.append([r.uniform(10, 54), 64.0, -r.uniform(38, 50), r.random(), r.uniform(0.9, 1.4)])

    def _burst(self, x: float, y: float, hue: float) -> None:
        r = self.rnd
        count = r.randrange(26, 44)
        speed = r.uniform(14, 22)
        two = r.random() < 0.35
        for i in range(count):
            a = i / count * math.tau + r.uniform(-0.1, 0.1)
            s = speed * r.uniform(0.75, 1.0)
            h = (hue + (0.5 if two and i % 2 else 0)) % 1.0
            life = r.uniform(1.2, 2.0)
            self.sparks.append([x, y, math.cos(a) * s, math.sin(a) * s, life, h, life])
        self.flash = 1.0

    def render(self, ctx: RenderContext) -> Image.Image:
        dt = 0.0 if self._last is None or ctx.t - self._last > 1 else ctx.t - self._last
        self._last = ctx.t
        if ctx.t >= self._next:
            self._launch()
            self._next = ctx.t + self.rnd.uniform(0.6, 2.2)
        for rk in self.rockets[:]:
            rk[1] += rk[2] * dt
            rk[2] += self.GRAVITY * 0.5 * dt
            rk[4] -= dt
            if rk[4] <= 0 or rk[2] > -6:
                self.rockets.remove(rk)
                self._burst(rk[0], rk[1], rk[3])
        for sp in self.sparks:
            sp[0] += sp[2] * dt
            sp[1] += sp[3] * dt
            sp[2] *= 1 - 1.6 * dt
            sp[3] = sp[3] * (1 - 1.6 * dt) + self.GRAVITY * dt
            sp[4] -= dt
        self.sparks = [s for s in self.sparks if s[4] > 0 and -5 < s[0] < 69 and s[1] < 70]
        self.flash = max(0.0, self.flash - dt * 2.5)
        k = ctx.scale
        W, H = ctx.width, ctx.height
        g = int(6 * self.flash)
        img = Image.new("RGB", (W, H), (g, g, int(g * 1.5)))
        draw = ImageDraw.Draw(img)
        for x, y, _, _, _ in self.rockets:
            x, y = int(x), int(y)
            draw.rectangle((x * k, y * k, x * k + k - 1, y * k + 2 * k - 1), fill=(255, 220, 160))
            draw.point((x * k, y * k + 3 * k), fill=(120, 80, 40))
        for x, y, vx, vy, life, hue, top in self.sparks:
            q = life / top
            r, gg, b = colorsys.hsv_to_rgb(hue, 0.75 * min(1.0, 1.4 - q), 1.0)
            fade = q ** 1.3
            if q > 0.85:  # first moment: white hot
                r, gg, b = 1.0, 1.0, 0.95
            c = (int(255 * r * fade), int(255 * gg * fade), int(255 * b * fade))
            tail = int((x - vx * 0.05) * k), int((y - vy * 0.05) * k)
            ix, iy = int(x * k), int(y * k)
            draw.line((tail, (ix, iy)), fill=tuple(v // 3 for v in c), width=k)
            draw.rectangle((ix, iy, ix + k - 1, iy + k - 1), fill=c)
        return img


_FISH = [
    "..xx....",
    ".xxxx..x",
    "xoxxxxxx",
    "xxxxxx.x",
    ".xxxx...",
]


class Aquarium:
    """Fish, bubbles and waving plants in blue water."""

    FPS = 20.0

    def __init__(self, seed: int = 4) -> None:
        r = random.Random(seed)
        self.rnd = r
        colors = [(255, 140, 30), (250, 210, 40), (240, 80, 120), (90, 200, 255), (160, 120, 255)]
        self.fish = [[r.uniform(0, 64), r.uniform(8, 44), r.choice((-1, 1)) * r.uniform(4, 9), colors[i % len(colors)],
                      r.uniform(0, 6.3)] for i in range(5)]
        self.bubbles = [[r.uniform(0, 64), r.uniform(0, 64), r.uniform(6, 12)] for _ in range(10)]
        self.plants = [(x, r.randrange(10, 22), r.uniform(0, 6.3)) for x in (5, 9, 22, 40, 51, 58)]
        self._last: float | None = None

    def render(self, ctx: RenderContext) -> Image.Image:
        dt = 0.0 if self._last is None or ctx.t - self._last > 1 else ctx.t - self._last
        self._last = ctx.t
        img = Image.new("RGB", (64, 64))
        draw = ImageDraw.Draw(img)
        for y in range(64):
            q = y / 63
            draw.line((0, y, 64, y), fill=(int(4 + 6 * q), int(40 - 22 * q), int(90 - 45 * q)))
        # light rays from the surface
        for i in range(3):
            x = 12 + i * 20 + 6 * math.sin(ctx.t * 0.3 + i)
            draw.polygon(((x, 0), (x + 5, 0), (x - 6, 60), (x - 9, 60)), fill=(10, 52, 102))
        # sand and plants
        for x in range(64):
            h = 58 + int(1.5 * math.sin(x * 0.4))
            draw.line((x, h, x, 64), fill=(150, 120, 70) if (x * 7) % 5 else (170, 140, 90))
        for x0, height, ph in self.plants:
            for j in range(height):
                sway = math.sin(ctx.t * 1.1 + ph + j * 0.25) * j * 0.12
                y = 58 - j
                c = (30, 140 - j * 3, 60) if j % 3 else (40, 170 - j * 3, 70)
                draw.point((x0 + sway, y), fill=c)
        for f in self.fish:
            f[0] += f[2] * dt
            f[1] += math.sin(ctx.t * 0.8 + f[4]) * 2 * dt
            if f[0] > 72 or f[0] < -10:  # turn around off-screen
                f[2] = -f[2]
                f[1] = self.rnd.uniform(8, 46)
            body = f[3]
            dark = tuple(c // 2 for c in body)
            for row, line in enumerate(_FISH):
                for col, ch in enumerate(line):
                    if ch == ".":
                        continue
                    cx = col if f[2] < 0 else 7 - col
                    c = (20, 20, 30) if ch == "o" else (dark if row == 4 or (col == 7) else body)
                    draw.point((f[0] + cx, f[1] + row), fill=c)
        for b in self.bubbles:
            b[1] -= b[2] * dt
            if b[1] < -2:
                b[0], b[1] = self.rnd.uniform(2, 62), 60
            x = b[0] + math.sin(ctx.t * 2 + b[2]) * 0.8
            draw.point((x, b[1]), fill=(150, 200, 240))
        return img.resize((ctx.width, ctx.height), Image.Resampling.NEAREST)


class Code:
    """Columns of falling characters in the clock colour, bright at the head."""

    FPS = 20.0
    CHARS = "0123456789ABCDEFXYZ<>=+*"

    def __init__(self, seed: int = 13) -> None:
        self.rnd = random.Random(seed)
        self.cols: list[list[float]] = []
        self._layout = None
        self._last: float | None = None
        self.glyphs: dict[tuple[int, int], str] = {}

    def render(self, ctx: RenderContext) -> Image.Image:
        from .. import fonts
        f = fonts.get(1) if ctx.scale == 1 else fonts.get(ctx.scale - 1)
        cw, ch = max(f.advance("0") for _ in [0]) + max(1, ctx.scale), f.line_height
        ncols, nrows = ctx.width // cw, ctx.height // ch + 1
        if self._layout != (ncols, nrows):
            self._layout = (ncols, nrows)
            self.cols = [[self.rnd.uniform(-nrows, nrows), self.rnd.uniform(4, 10), self.rnd.randrange(6, nrows + 4)]
                         for _ in range(ncols)]
        dt = 0.0 if self._last is None or ctx.t - self._last > 1 else ctx.t - self._last
        self._last = ctx.t
        img = Image.new("RGB", (ctx.width, ctx.height))
        draw = ImageDraw.Draw(img)
        color = hex_rgb(ctx.settings.idle.color)
        x0 = (ctx.width - ncols * cw) // 2
        for i, col in enumerate(self.cols):
            col[0] += col[1] * dt
            head = int(col[0])
            if head - col[2] > nrows:
                col[0], col[1], col[2] = -self.rnd.uniform(0, nrows), self.rnd.uniform(4, 10), self.rnd.randrange(6, nrows + 4)
            for j in range(int(col[2])):
                row = head - j
                if not 0 <= row < nrows:
                    continue
                key = (i, row)
                if key not in self.glyphs or self.rnd.random() < 0.02:
                    self.glyphs[key] = self.rnd.choice(self.CHARS)
                fade = 1 - j / col[2]
                c = (230, 255, 230) if j == 0 else tuple(int(v * fade * 0.9) for v in color)
                fonts.draw_text(draw, (x0 + i * cw, row * ch), self.glyphs[key], c, font=f)
        return img
