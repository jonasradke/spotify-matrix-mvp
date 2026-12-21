"""Clock with date, weather outside and the room climate (idle mode "Uhr + Info").

Weather and room come from Home Assistant (``state.info``); a part that is missing or
stale is left out and the rest moves up, so without Home Assistant this is clock + date.
"""

from __future__ import annotations

from PIL import Image, ImageDraw

from .. import fonts
from .base import IDLE_FPS, MOTION_FPS, Crossfade, RenderContext, Screen, dim, hex_rgb
from .clock import TICK_FADE_S, WEEKDAYS_DE, time_font
from ..countdown import upcoming
from ..sources.rain import MAX_AGE_S as RAIN_MAX_AGE

COUNTDOWN_DAYS = 100  # a countdown shows as a line on "Uhr + Info" from this many days ahead
_BONUS_SIDE = {"rain", "pour", "star", "gift", "plane", "cake", "heart", "tree", "party"}

# 9x9 pixel icons, drawn k times larger. Letters are colours (see _INK), "." is dark.
_ICONS = {
    "sun": [
        "....y....",
        ".y.....y.",
        "...yyy...",
        "..yyyyy..",
        "y.yyyyy.y",
        "..yyyyy..",
        "...yyy...",
        ".y.....y.",
        "....y....",
    ],
    "moon": [
        "..mmmm...",
        ".mmm.....",
        "mmm......",
        "mmm......",
        "mmm......",
        "mmm......",
        ".mmm.....",
        "..mmmm...",
        ".........",
    ],
    "partly": [
        "y.y......",
        ".yyy.....",
        "yyyyy....",
        ".yyy.ww..",
        "y.ywwwww.",
        "..wwwwwww",
        ".wwwwwwww",
        "..wwwwww.",
        ".........",
    ],
    "partly_night": [
        ".mmm.....",
        "mm.......",
        "mm.......",
        "mm...ww..",
        ".mmwwwww.",
        "..wwwwwww",
        ".wwwwwwww",
        "..wwwwww.",
        ".........",
    ],
    "cloud": [
        ".........",
        ".........",
        "...ggg...",
        "..ggggg..",
        ".ggggggg.",
        "ggggggggg",
        "ggggggggg",
        ".ggggggg.",
        ".........",
    ],
    "rain": [
        "...ggg...",
        ".ggggggg.",
        "ggggggggg",
        ".ggggggg.",
        ".........",
        ".b..b..b.",
        "b..b..b..",
        ".........",
        ".b..b..b.",
    ],
    "pour": [
        "...ggg...",
        ".ggggggg.",
        "ggggggggg",
        ".ggggggg.",
        ".b.b.b.b.",
        "b.b.b.b..",
        ".b.b.b.b.",
        "b.b.b.b..",
        ".b.b.b.b.",
    ],
    "snow": [
        "...ggg...",
        ".ggggggg.",
        "ggggggggg",
        ".ggggggg.",
        ".........",
        ".s...s...",
        "...s...s.",
        ".s...s...",
        ".........",
    ],
    "storm": [
        "...ggg...",
        ".ggggggg.",
        "ggggggggg",
        ".gggyggg.",
        "....yy...",
        "...yy....",
        "..yyyy...",
        "....y....",
        "...y.....",
    ],
    "fog": [
        ".........",
        "ggggggg..",
        ".........",
        "..ggggggg",
        ".........",
        "ggggggg..",
        ".........",
        "..ggggggg",
        ".........",
    ],
    "wind": [
        ".........",
        "wwwwww...",
        "......w..",
        "wwwwwww..",
        ".........",
        "wwwwwwww.",
        "........w",
        "wwwwwww..",
        ".........",
    ],
    "house": [
        "....h....",
        "...hhh...",
        "..hhhhh..",
        ".hhhhhhh.",
        "hhhhhhhhh",
        ".h.....h.",
        ".h.hhh.h.",
        ".h.h.h.h.",
        ".hhh.hhh.",
    ],
    # countdown icons
    "star": [
        "....y....",
        "....y....",
        "...yyy...",
        "yyyyyyyyy",
        ".yyyyyyy.",
        "..yyyyy..",
        "..yy.yy..",
        ".yy...yy.",
        ".y.....y.",
    ],
    "gift": [
        "..r...r..",
        "...r.r...",
        "rrrrrrrrr",
        "rrrryrrrr",
        "....y....",
        "pppp.pppp",
        "pppp.pppp",
        "pppp.pppp",
        "pppp.pppp",
    ],
    "plane": [
        "....w....",
        "....w....",
        "...www...",
        ".wwwwwww.",
        "wwwwwwwww",
        "....w....",
        "....w....",
        "...www...",
        "..ww.ww..",
    ],
    "cake": [
        "..y.y.y..",
        "..r.r.r..",
        ".wwwwwww.",
        ".ppppppp.",
        ".wwwwwww.",
        "ppppppppp",
        "ppppppppp",
        "wwwwwwwww",
        ".........",
    ],
    "heart": [
        ".........",
        ".rr...rr.",
        "rrrr.rrrr",
        "rrrrrrrrr",
        "rrrrrrrrr",
        ".rrrrrrr.",
        "..rrrrr..",
        "...rrr...",
        "....r....",
    ],
    "tree": [
        "....y....",
        "...ttt...",
        "..ttrtt..",
        "...ttt...",
        "..ttttt..",
        ".tttyttt.",
        "ttttttttt",
        "....h....",
        "...hhh...",
    ],
    "party": [
        "y.....b..",
        "..r......",
        "......y..",
        ".b..p....",
        "....pp..r",
        "...pppp..",
        "..ppyppp.",
        ".pppppppp",
        "ppppppppp",
    ],
}
_INK = {"y": (255, 190, 30), "m": (200, 205, 255), "w": (220, 225, 235), "g": (150, 160, 175),
        "b": (60, 140, 255), "s": (255, 255, 255),
        "r": (240, 50, 60), "p": (230, 90, 200), "t": (40, 170, 70), "h": (140, 90, 50)}

# Home Assistant weather conditions -> icon (day, night)
_CONDITIONS = {
    "sunny": ("sun", "moon"), "clear-night": ("moon", "moon"),
    "partlycloudy": ("partly", "partly_night"), "cloudy": ("cloud", "cloud"),
    "rainy": ("rain", "rain"), "pouring": ("pour", "pour"), "hail": ("snow", "snow"),
    "snowy": ("snow", "snow"), "snowy-rainy": ("snow", "snow"),
    "lightning": ("storm", "storm"), "lightning-rainy": ("storm", "storm"),
    "fog": ("fog", "fog"), "windy": ("wind", "wind"), "windy-variant": ("wind", "wind"),
}

CO2_OK, CO2_HIGH = 1000, 1500  # ppm: green below OK, amber until HIGH, then red and "Lüften"
_CO2_COLORS = ((0, 200, 90), (255, 170, 0), (255, 50, 40))
_TEXT = (225, 225, 225)
_RAIN = (110, 175, 255)
_SUB = (130, 130, 130)
_SUB_SMALL = (175, 175, 175)  # small text on a 64 px panel needs more light to read


def co2_level(ppm: float) -> int:
    return 0 if ppm < CO2_OK else (1 if ppm < CO2_HIGH else 2)


def fmt_temp(t: float, decimals: int = 0) -> str:
    v = round(t, decimals)
    if v == 0:
        v = 0  # no "-0°"
    s = f"{v:.{decimals}f}" if decimals else f"{int(v)}"
    return s.replace(".", ",") + "°"


def weather_icon(weather: dict) -> str:
    day, night = _CONDITIONS.get(str(weather.get("condition", "")), ("cloud", "cloud"))
    return night if weather.get("night") else day


def draw_icon(draw: ImageDraw.ImageDraw, x: int, y: int, name: str, k: int, ink: dict | None = None) -> None:
    colors = {**_INK, **(ink or {})}
    for row, line in enumerate(_ICONS[name]):
        for col, ch in enumerate(line):
            if ch != ".":
                draw.rectangle((x + col * k, y + row * k, x + col * k + k - 1, y + row * k + k - 1), fill=colors[ch])


ICON = 9  # icon size in pixels at k = 1


class InfoScreen(Screen):
    """HH:MM, weekday and date, then one line for the weather and one for the room."""

    def __init__(self) -> None:
        self._fade = Crossfade(TICK_FADE_S)

    def fps(self, ctx: RenderContext) -> float:
        return MOTION_FPS if self._fade.active else IDLE_FPS

    def rows(self, ctx: RenderContext) -> list[tuple[str, dict, str, str]]:
        """(icon, icon colours, main text, side text) per info line that has data."""
        out = []
        w = ctx.state.info.fresh("weather", ctx.t)
        if "temp" in w:
            side = ""
            if "high" in w and "low" in w:
                side = f"{fmt_temp(w['high'])[:-1]}/{fmt_temp(w['low'])[:-1]}"
            out.append((weather_icon(w), {}, fmt_temp(w["temp"]), side))
        rain = self.rain_row(ctx)
        if rain:
            out.append(rain)
        r = ctx.state.info.fresh("room", ctx.t)
        if "temp" in r or "co2" in r:
            level = co2_level(r["co2"]) if "co2" in r else 0
            ink = {"h": _CO2_COLORS[level] if "co2" in r else (150, 150, 150)}
            main = fmt_temp(r["temp"], 1) if "temp" in r else f"{int(r['co2'])}"
            side = "Lüften" if level == 2 else (f"{int(round(r['humidity']))}%" if "humidity" in r else "")
            out.append(("house", ink, main, side))
        if ctx.settings.idle.countdown_info:
            ahead = [c for c in upcoming(ctx.settings.idle.countdowns, ctx.now.date()) if c["days"] <= COUNTDOWN_DAYS]
            if ahead:
                c = ahead[0]
                main = "Heute!" if c["days"] == 0 else ("Morgen" if c["days"] == 1 else f"{c['days']} T")
                out.append((c["icon"], {}, main, c["name"]))
        return out

    @staticmethod
    def rain_row(ctx: RenderContext) -> tuple | None:
        """Rain icon and when: "in 20 min" / "ab 14:30" (+ "bis 15:10"), or "bis 15:10" while it rains."""
        rain = ctx.state.rain
        if not ctx.settings.idle.rain or rain is None or ctx.t - rain.at > RAIN_MAX_AGE:
            return None
        now = ctx.now.astimezone()
        r = rain.summary(now)
        if r is None:
            return None
        icon = "pour" if r["heavy"] else "rain"
        until = f"bis {r['end'].astimezone(now.tzinfo):%H:%M}" if r["end"] else ""
        if r["now"]:
            return icon, {"text": _RAIN}, until or ("Starkregen" if r["heavy"] else "Regen"), ""
        minutes = (r["start"] - now).total_seconds() / 60
        when = "gleich" if minutes < 3 else (f"in {round(minutes / 5) * 5} min" if minutes < 60
                                              else f"ab {r['start'].astimezone(now.tzinfo):%H:%M}")
        return icon, {"text": _RAIN}, when, until

    def render(self, ctx: RenderContext) -> Image.Image:
        rows = self.rows(ctx)
        key = (ctx.now.strftime("%H:%M %d"), ctx.settings.idle.color, ctx.width, tuple((r[0], r[2], r[3]) for r in rows),
               tuple(str(r[1]) for r in rows))
        return self._fade.apply(key, self._draw(ctx, rows), ctx.t)

    def _draw(self, ctx: RenderContext, rows: list) -> Image.Image:
        img = self.blank(ctx)
        draw = ImageDraw.Draw(img)
        k = ctx.scale
        color = hex_rgb(ctx.settings.idle.color)
        W, H = ctx.width, ctx.height
        date = f"{WEEKDAYS_DE[ctx.now.weekday()]} {ctx.now:%d.%m.}"
        icon = ICON * k
        # one text size for all info lines: the largest in which the widest line fits;
        # a line whose side value does not fit even in the smallest size drops it
        avail = W - 6 * k - icon - 3 * k
        side_font = None
        if rows and k == 1:
            # a 64 px panel: the values as tall as the icon, the side values (high/low, humidity) small
            row_font = min((fonts.fit(m, avail, icon - 1) for _, _, m, _ in rows), key=lambda f: f.cap)
            side_font = fonts.get(1)
            rows = [(n, ink, m, s if not s or fonts.text_width(m, font=row_font) + 4 + fonts.text_width(s, font=side_font)
                     <= avail else "") for n, ink, m, s in rows]
        elif rows:
            # the rain row's "bis 15:10" is a bonus: it never makes the other rows smaller
            row_font = min((fonts.fit(f"{m}  {s}" if s and n not in _BONUS_SIDE else m, avail, fonts.get(k).cap)
                            for n, _, m, s in rows), key=lambda f: f.cap)
            rows = [(n, ink, m, s if not s or fonts.text_width(f"{m}  {s}", font=row_font) <= avail else "")
                    for n, ink, m, s in rows]
        else:
            row_font = None
        # the biggest clock for which everything fits with a margin
        for share in ((0.4,) if not rows else [x / 100 for x in range(42, 15, -1)]):
            big, sp = time_font(W, int(H * share), k)
            small = fonts.fit("Mo 88.88.", W - 6 * k, max(6, int(big.cap * 0.4)))
            heights = [big.cap, small.cap] + [icon] * len(rows)
            gaps = [max(3 * k, big.cap // 4)] + ([5 * k] if rows else []) + [4 * k] * max(0, len(rows) - 1)
            if sum(heights) + sum(gaps) <= H - 6 * k:
                break
        y = (H - sum(heights) - sum(gaps)) // 2
        fonts.draw_centered(draw, W, y, ctx.now.strftime("%H:%M"), color, spacing=sp, font=big)
        y += big.cap + gaps[0]
        fonts.draw_centered(draw, W, y, date, dim(color, 0.6, floor=40), font=small)
        y += small.cap
        for i, (name, ink, main, side) in enumerate(rows):
            y += gaps[1 + i]
            self._row(draw, W, y, k, icon, row_font, name, ink, main, side, side_font)
            y += icon
        return img

    @staticmethod
    def _row(draw, W, y, k, icon, f, name, ink, main, side, side_font=None) -> None:
        """Icon on the left, main value after it, side value after a gap; centered as a group."""
        sf = side_font or f
        main_w = fonts.text_width(main, font=f)
        side_w = fonts.text_width(side, font=sf) if side else 0
        gap = 4 * k if side else 0
        total = icon + 3 * k + main_w + gap + side_w
        x = (W - total) // 2
        draw_icon(draw, x, y, name, k, ink)
        ty = y + (icon - f.cap) // 2
        fonts.draw_text(draw, (x + icon + 3 * k, ty), main, (ink or {}).get("text", _TEXT), font=f)
        if side:
            side_color = _CO2_COLORS[2] if side == "Lüften" else (_SUB_SMALL if side_font else _SUB)
            sy = ty + f.cap - sf.cap  # small side values sit on the same baseline
            fonts.draw_text(draw, (x + total - side_w, sy), side, side_color, font=sf)
