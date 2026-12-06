"""Clock faces for "Uhr" besides the plain digits (setting idle.clock):

  words   German word clock: "viertel nach drei", with a dot per minute past the five
  analog  round face with a sweeping second hand
  binary  BCD columns for hours, minutes and seconds, digits underneath
  scene   a pixel landscape whose sky follows the sun (and the weather), time on top
"""

from __future__ import annotations

import math
import random
from datetime import datetime

from PIL import Image, ImageDraw

from .. import fonts
from ..brightness import sun_elevation
from ..sources.rain import where
from .base import Crossfade, RenderContext, dim, ease, hex_rgb
from .text import wrap


def _time_font(width, max_h, k):
    from .clock import time_font  # (clock imports this module)
    return time_font(width, max_h, k)

HOURS_DE = ("zwölf", "eins", "zwei", "drei", "vier", "fünf", "sechs", "sieben", "acht", "neun", "zehn", "elf")
_PHRASES = ("{h} Uhr", "fünf nach {h}", "zehn nach {h}", "viertel nach {h}", "zwanzig nach {h}",
            "fünf vor halb {n}", "halb {n}", "fünf nach halb {n}", "zwanzig vor {n}", "viertel vor {n}",
            "zehn vor {n}", "fünf vor {n}")


def words_for(now: datetime) -> str:
    """The time in words, as a German word clock says it (rounded down to five minutes)."""
    step = now.minute // 5
    h, n = HOURS_DE[now.hour % 12], HOURS_DE[(now.hour + 1) % 12]
    if step == 0 and h == "eins":
        h = "ein"  # "ein Uhr"
    return _PHRASES[step].format(h=h, n=n)


class WordClock:
    """The phrase as big as it fits, word lines centred; the minutes past the five as dots."""

    def __init__(self) -> None:
        self._fade = Crossfade(0.8)

    def fps(self, ctx: RenderContext) -> float:
        return 30.0 if self._fade.active else 10.0

    def render(self, ctx: RenderContext) -> Image.Image:
        key = (ctx.now.strftime("%H:%M"), ctx.settings.idle.color, ctx.width, fonts.active())
        return self._fade.apply(key, self._draw(ctx), ctx.t)

    def _draw(self, ctx: RenderContext) -> Image.Image:
        k, W, H = ctx.scale, ctx.width, ctx.height
        img = Image.new("RGB", (W, H))
        draw = ImageDraw.Draw(img)
        color = hex_rgb(ctx.settings.idle.color)
        text = words_for(ctx.now)
        dots = ctx.now.minute % 5
        room_w, room_h = W - 6 * k, H - 14 * k
        best = None
        for f in sorted(fonts.family(fonts.active()).values(), key=lambda f: f.cap):
            lines = wrap(text, room_w, f)
            if any(fonts.text_width(l, font=f) > room_w for l in lines) or len(lines) > 4:
                continue
            height = len(lines) * f.line_height - (f.line_height - f.cap)
            if height <= room_h:
                best = (f, lines, height)
        f, lines, height = best or (fonts.get(k), wrap(text, room_w, fonts.get(k)), 0)
        y = (H - height) // 2
        for i, line in enumerate(lines):
            # the hour word glows a little brighter than the rest
            last = i == len(lines) - 1
            fonts.draw_centered(draw, W, y + i * f.line_height, line, color if last else dim(color, 0.8, 30), font=f)
        # one dot per minute past the five, in the corners like on a real word clock
        size = 2 * k
        corners = [(2 * k, 2 * k), (W - 2 * k - size, 2 * k), (W - 2 * k - size, H - 2 * k - size),
                   (2 * k, H - 2 * k - size)]
        for i, (x, yy) in enumerate(corners):
            fill = color if i < dots else dim(color, 0.12)
            draw.rectangle((x, yy, x + size - 1, yy + size - 1), fill=fill)
        return img


class AnalogClock:
    """A round face drawn three times larger and scaled down, so the hands are smooth."""

    SS = 3

    def fps(self, ctx: RenderContext) -> float:
        return 15.0

    def render(self, ctx: RenderContext) -> Image.Image:
        W, H, ss = ctx.width, ctx.height, self.SS
        big = Image.new("RGB", (W * ss, H * ss))
        draw = ImageDraw.Draw(big)
        color = hex_rgb(ctx.settings.idle.color)
        cx, cy = W * ss / 2, H * ss / 2
        r = min(W, H) * ss / 2 - 2 * ss
        k = ctx.scale
        for i in range(60):
            a = math.radians(i * 6)
            major = i % 5 == 0
            if not major and k == 1:
                continue  # minute ticks are too fine for 64 px
            inner = r - (5 if i % 15 == 0 else 3 if major else 1.5) * ss * k
            w = (1.4 if i % 15 == 0 else 1.0 if major else 0.6) * ss * k
            tone = (200, 200, 200) if i % 15 == 0 else (110, 110, 110) if major else (50, 50, 50)
            draw.line((cx + inner * math.sin(a), cy - inner * math.cos(a), cx + r * math.sin(a), cy - r * math.cos(a)),
                      fill=tone, width=max(1, round(w)))
        now = ctx.now
        sec = now.second + now.microsecond / 1e6
        minute = now.minute + sec / 60
        hour = now.hour % 12 + minute / 60

        def hand(angle: float, length: float, width: float, fill, tail: float = 0.0) -> None:
            a = math.radians(angle)
            x0, y0 = cx - tail * math.sin(a), cy + tail * math.cos(a)
            x1, y1 = cx + length * math.sin(a), cy - length * math.cos(a)
            draw.line((x0, y0, x1, y1), fill=fill, width=max(1, round(width)))
            rr = width / 2
            draw.ellipse((x1 - rr, y1 - rr, x1 + rr, y1 + rr), fill=fill)  # round tip

        hand(hour * 30, r * 0.52, 2.6 * ss * k, (235, 235, 235))
        hand(minute * 6, r * 0.8, 1.8 * ss * k, (235, 235, 235))
        hand(sec * 6, r * 0.86, 0.9 * ss * k, color, tail=r * 0.18)
        dot = 1.8 * ss * k
        draw.ellipse((cx - dot, cy - dot, cx + dot, cy + dot), fill=color)
        return big.resize((W, H), Image.Resampling.LANCZOS)


class BinaryClock:
    """Six columns (H H M M S S), each digit in binary from the bottom up; digits below."""

    BITS = (2, 4, 3, 4, 3, 4)

    def fps(self, ctx: RenderContext) -> float:
        return 10.0

    def render(self, ctx: RenderContext) -> Image.Image:
        k, W, H = ctx.scale, ctx.width, ctx.height
        img = Image.new("RGB", (W, H))
        draw = ImageDraw.Draw(img)
        color = hex_rgb(ctx.settings.idle.color)
        digits = ctx.now.strftime("%H%M%S")
        f = fonts.get(k)
        label_h = f.cap + 4 * k
        cell = min((W - 8 * k) // 7, (H - label_h - 8 * k) // 4)
        dot = max(2, cell - 2 * k)
        group_gap = cell // 2
        total = 6 * cell + 2 * group_gap
        x0 = (W - total) // 2
        y_bottom = (H - label_h - 4 * cell) // 2 + 4 * cell
        for col, (d, bits) in enumerate(zip(digits, self.BITS)):
            x = x0 + col * cell + (col // 2) * group_gap
            v = int(d)
            for b in range(4):
                if b >= bits:
                    continue
                on = (v >> b) & 1
                y = y_bottom - (b + 1) * cell
                fill = color if on else dim(color, 0.1)
                draw.rounded_rectangle((x + (cell - dot) // 2, y + (cell - dot) // 2,
                                        x + (cell - dot) // 2 + dot - 1, y + (cell - dot) // 2 + dot - 1),
                                       radius=max(0, dot // 3), fill=fill)
            tw = fonts.text_width(d, font=f)
            fonts.draw_text(draw, (x + (cell - tw) // 2, y_bottom + 3 * k), d, dim(color, 0.55, 40), font=f)
        return img


# --- landscape ------------------------------------------------------------------------------

# sky colours (top, horizon) by sun elevation in degrees
_SKY = ((-18, (2, 3, 10), (6, 8, 22)), (-8, (6, 8, 28), (30, 26, 60)), (-3, (30, 30, 80), (190, 80, 70)),
        (2, (50, 70, 160), (245, 140, 70)), (10, (40, 100, 210), (150, 190, 240)),
        (40, (25, 95, 220), (120, 180, 245)))
_GREY_SKY = ((-18, (3, 3, 6), (8, 8, 12)), (-3, (25, 25, 35), (70, 60, 65)), (5, (80, 88, 100), (130, 135, 145)),
             (40, (110, 120, 135), (165, 170, 180)))
CLOUDY = {"cloudy": 6, "partlycloudy": 3, "rainy": 7, "pouring": 8, "snowy": 6, "snowy-rainy": 7, "hail": 7,
          "lightning": 8, "lightning-rainy": 8, "fog": 5, "windy": 3, "windy-variant": 4}
GREY = {"cloudy", "rainy", "pouring", "snowy", "snowy-rainy", "hail", "lightning", "lightning-rainy", "fog"}


def _mix(a, b, t: float) -> tuple[int, int, int]:
    return tuple(int(x + (y - x) * t) for x, y in zip(a, b))  # type: ignore[return-value]


def _sky(elev: float, grey: bool) -> tuple[tuple, tuple]:
    keys = _GREY_SKY if grey else _SKY
    if elev <= keys[0][0]:
        return keys[0][1], keys[0][2]
    for (e0, t0, h0), (e1, t1, h1) in zip(keys, keys[1:]):
        if elev <= e1:
            q = ease((elev - e0) / (e1 - e0))
            return _mix(t0, t1, q), _mix(h0, h1, q)
    return keys[-1][1], keys[-1][2]


class SceneClock:
    """Hills, a little house and the sky of this moment; the time large in the sky.

    Drawn on a 64 px canvas (pixel art) and scaled up; the time is drawn at full resolution.
    """

    N = 64
    HORIZON = 44

    def __init__(self, seed: int = 5) -> None:
        rnd = random.Random(seed)
        self.stars = [(rnd.randrange(64), rnd.randrange(34), rnd.uniform(0, 6.3), rnd.uniform(0.4, 1.0))
                      for _ in range(36)]
        self.clouds = [(rnd.uniform(0, 1), rnd.uniform(4, 24), rnd.uniform(0.6, 1.4), rnd.randrange(1000))
                       for _ in range(8)]
        self.drops = [(rnd.uniform(0, 64), rnd.uniform(0, 64), rnd.uniform(0.7, 1.3)) for _ in range(40)]
        self._hills = self._ridges()
        self._day_key = None
        self._day = (7 * 60.0, 17 * 60.0, 20.0)

    def daylight(self, ctx: RenderContext) -> tuple[float, float, float]:
        """Sunrise and sunset (minutes after midnight) and the highest elevation today."""
        place = where(ctx.settings, ctx.state, ctx.t) or (51.0, 10.0)
        key = (ctx.now.date(), place)
        if key != self._day_key:
            day = ctx.now.astimezone().replace(hour=0, minute=0, second=0, microsecond=0)
            from datetime import timedelta
            samples = [(m, sun_elevation(place[0], place[1], day + timedelta(minutes=m))) for m in range(0, 1440, 10)]
            up = [m for m, e in samples if e > 0]
            top = max(e for _, e in samples)
            self._day = (up[0], up[-1] + 10, top) if up else (12 * 60.0, 12 * 60.0, top)
            self._day_key = key
        return self._day

    @staticmethod
    def _ridges() -> list[list[int]]:
        back = [int(36 + 4 * math.sin(x / 9.0) + 2 * math.sin(x / 3.7 + 1)) for x in range(64)]
        front = [int(46 + 3 * math.sin(x / 11.0 + 2) + 1.5 * math.sin(x / 5.1)) for x in range(64)]
        return [back, front]

    def fps(self, ctx: RenderContext) -> float:
        w = ctx.state.info.fresh("weather", ctx.t).get("condition", "")
        return 15.0 if w in CLOUDY or w in GREY else 6.0

    def elevation(self, ctx: RenderContext) -> float:
        place = where(ctx.settings, ctx.state, ctx.t) or (51.0, 10.0)
        try:
            return sun_elevation(place[0], place[1], ctx.now.astimezone())
        except (ValueError, OverflowError):
            return 30.0 if 7 <= ctx.now.hour < 19 else -20.0

    def render(self, ctx: RenderContext) -> Image.Image:
        n, hz = self.N, self.HORIZON
        img = Image.new("RGB", (n, n))
        px = img.load()
        draw = ImageDraw.Draw(img)
        weather = ctx.state.info.fresh("weather", ctx.t)
        cond = str(weather.get("condition", ""))
        raining = ctx.state.rain is not None and ctx.t - ctx.state.rain.at < 1200 and (
            (ctx.state.rain.summary(ctx.now.astimezone()) or {}).get("now", False))
        if raining and cond not in ("rainy", "pouring", "lightning-rainy", "snowy", "snowy-rainy"):
            cond = "rainy"
        elev = self.elevation(ctx)
        top, horizon = _sky(elev, cond in GREY)
        for y in range(hz + 4):
            c = _mix(top, horizon, (y / (hz + 3)) ** 1.6)
            draw.line((0, y, n, y), fill=c)
        night = max(0.0, min(1.0, (-elev - 2) / 8))  # 0 by day .. 1 at night
        # stars (not behind clouds)
        if night > 0 and cond not in GREY:
            for x, y, ph, b in self.stars:
                tw = 0.6 + 0.4 * math.sin(ctx.t * 1.3 + ph)
                v = int(200 * night * b * tw)
                if v > 10:
                    px[x, y] = tuple(min(255, max(p, v)) for p in px[x, y])
        # sun or moon on an arc over the day
        minutes = ctx.now.hour * 60 + ctx.now.minute + ctx.now.second / 60
        rise, set_, highest = self.daylight(ctx)
        if elev > -4:
            # along today's arc: rises on the left, sets on the right, highest at noon
            q = (minutes - rise) / max(1.0, set_ - rise)
            sx = int(6 + max(-0.05, min(1.05, q)) * (n - 12))
            sy = int(hz - 2 - max(-1.0, elev) / max(10.0, highest) * (hz - 22))
            if elev > 0:  # up = visible above the hills, however low
                sy = min(sy, self._hills[0][max(0, min(n - 1, sx))] - 3)
            sun = _mix((255, 120, 40), (255, 235, 150), min(1.0, max(0.0, elev / 15)))
            if cond not in GREY:
                draw.ellipse((sx - 4, sy - 4, sx + 4, sy + 4), fill=_mix(horizon, sun, 0.35))
            draw.ellipse((sx - 3, sy - 3, sx + 3, sy + 3), fill=sun if cond not in GREY else _mix(sun, top, 0.6))
        elif cond not in GREY:
            night_len = 1440 - (set_ - rise)
            q = ((minutes - set_) % 1440) / max(1.0, night_len)  # the moon crosses the night sky
            mx = int(6 + max(0.0, min(1.0, q)) * (n - 12))
            my = int(26 - 12 * math.sin(math.pi * max(0.0, min(1.0, q))))
            moon = (225, 228, 240)
            draw.ellipse((mx - 3, my - 3, mx + 3, my + 3), fill=moon)
            draw.ellipse((mx - 1, my - 4, mx + 5, my + 2), fill=px[min(n - 1, mx + 5), max(0, my - 5)])
        # clouds drifting with the wind
        count = CLOUDY.get(cond, 1 if night < 1 else 0)
        cloud = _mix((235, 238, 245), top, 0.25 + 0.6 * night) if cond not in GREY else _mix((150, 155, 165), top, 0.3 + 0.5 * night)
        for i, (x0, y, size, ph) in enumerate(self.clouds[:count]):
            x = ((x0 * (n + 30) + ctx.t * (0.6 + 0.3 * size)) % (n + 30)) - 15
            w = int(7 * size) + 4
            draw.ellipse((x, y, x + w, y + 5), fill=cloud)
            draw.ellipse((x + w * 0.25, y - 3, x + w * 0.25 + w * 0.5, y + 3), fill=cloud)
        # hills, darker at night
        hill_back = _mix((40, 110, 60), (6, 14, 12), night)
        hill_front = _mix((60, 150, 70), (8, 20, 14), night)
        if cond in ("snowy", "snowy-rainy", "hail"):
            hill_back, hill_front = _mix((190, 195, 210), (25, 28, 38), night), _mix((225, 230, 240), (32, 35, 45), night)
        for ridge, fill in zip(self._hills, (hill_back, hill_front)):
            for x, y in enumerate(ridge):
                draw.line((x, y, x, n), fill=fill)
        # a little house on the front hill; the window glows at night
        hx, hy = 44, self._hills[1][46] - 7
        wall = _mix((210, 190, 160), (30, 28, 30), night)
        roof = _mix((170, 60, 50), (35, 16, 18), night)
        draw.rectangle((hx, hy + 3, hx + 8, hy + 8), fill=wall)
        draw.polygon(((hx - 1, hy + 3), (hx + 4, hy - 1), (hx + 9, hy + 3)), fill=roof)
        glow = (255, 190, 80) if elev < 2 else _mix((90, 120, 160), (30, 40, 60), night)
        draw.rectangle((hx + 2, hy + 5, hx + 3, hy + 6), fill=glow)
        draw.rectangle((hx + 6, hy + 5, hx + 7, hy + 8), fill=_mix((100, 70, 50), (20, 15, 12), night))
        # rain or snow
        if cond in ("rainy", "pouring", "lightning-rainy", "snowy", "snowy-rainy", "hail"):
            snow = cond in ("snowy", "snowy-rainy", "hail")
            amount = 40 if cond == "pouring" else 22
            for x0, y0, sp in self.drops[:amount]:
                speed = 8 if snow else 45
                y = (y0 + ctx.t * speed * sp) % n
                x = (x0 + (math.sin(ctx.t + y0) * 2 if snow else -y * 0.15)) % n
                c = (230, 235, 245) if snow else _mix((120, 160, 230), top, 0.3)
                if snow:
                    px[int(x), int(y)] = c
                else:
                    draw.line((x, y, x - 1, y + 2), fill=c)
        if cond.startswith("lightning") and (ctx.t % 7) < 0.12:
            img = Image.blend(img, Image.new("RGB", img.size, (255, 255, 255)), 0.5)

        k = ctx.scale
        out = img.resize((ctx.width, ctx.height), Image.Resampling.NEAREST)
        draw = ImageDraw.Draw(out)
        f, sp = _time_font(ctx.width, int(ctx.height * 0.3), k)
        text = ctx.now.strftime("%H:%M")
        y = 5 * k
        x = (ctx.width - fonts.text_width(text, spacing=sp, font=f)) // 2
        shade = _mix(top, (0, 0, 0), 0.6)
        fonts.draw_text(draw, (x + k, y + k), text, shade, spacing=sp, font=f)
        fonts.draw_text(draw, (x, y), text, _mix((255, 255, 255), (190, 200, 230), night), spacing=sp, font=f)
        return out
