"""Synced lyrics over the cover: the line being sung, clean and calm.

- one text size per panel (it never jumps between lines), at most two rows (three on a
  64 px panel); longer lines are shown in even parts over the time they are sung
- a soft dark gradient at the bottom of the cover instead of a box
- a new line slides up into place while the old one slides away and fades
- in instrumental parts (empty line, or a line held for long) everything fades out
"""

from __future__ import annotations

from functools import lru_cache

from PIL import Image, ImageDraw

from .. import fonts
from .base import RenderContext, approach, ease
from .text import wrap

LEAD_MS = 150  # show a line a moment early: it reads as on time (plus the user's offset)
SLIDE_S = 0.45  # line change: the old line fades out, then the new one slides in
OUT_PART = 0.4  # share of SLIDE_S the old line takes to go
IN_FROM = 0.3  # the new line starts coming in here
HOLD_MS = 12000  # a line still on after this long is an instrumental part: fade out
SCRIM_RATE = 2.5  # gradient fade in/out, per second
SCRIM_KEEP = 0.18  # the cover behind the text keeps this much of its brightness
TEXT = (245, 245, 245)


def font_for(k: int) -> fonts.Font:
    """The largest font with capitals up to 6 px (64 px panel) or 8 px (128 px panel)."""
    limit = 6 if k == 1 else 8
    sizes = sorted(fonts.family(fonts.active()).values(), key=lambda f: f.cap)
    fitting = [f for f in sizes if f.cap <= limit] or sizes[:1]
    return fitting[-1]


def rows_for(k: int) -> int:
    return 3 if k == 1 else 2


@lru_cache(maxsize=8)
def _scrim(width: int, height: int, fade: int) -> Image.Image:
    """Mask for darkening: 0 at the top, rising smoothly over ``fade`` rows to full."""
    full = int(255 * (1 - SCRIM_KEEP))
    mask = Image.new("L", (width, height))
    draw = ImageDraw.Draw(mask)
    for y in range(height):
        a = ease(min(1.0, (y + 1) / max(1, fade)))
        draw.line((0, y, width, y), fill=int(full * a))
    return mask


class LyricsOverlay:
    def __init__(self) -> None:
        self._key: tuple = ()
        self._rows: list[str] = []
        self._prev: list[str] = []
        self._since = -1e9
        self._scrim = 0.0
        self._last_t: float | None = None

    def busy(self, t: float) -> bool:
        """Animating right now (the screen then asks for smooth frames)."""
        return t - self._since < SLIDE_S or 0.0 < self._scrim < 1.0

    def _current(self, ctx: RenderContext, f: fonts.Font) -> tuple[tuple, list[str]]:
        """Key and rows of what should be on screen now; no rows = nothing."""
        pb, lyr = ctx.state.playback, ctx.state.lyrics
        if pb is None or lyr is None or lyr.track_id != pb.track_id or not lyr.lines:
            return (), []
        ms = pb.progress_at(ctx.t) + LEAD_MS + ctx.settings.display.lyrics_offset
        idx, text = lyr.line_at(ms)
        if not text:
            return (pb.track_id, idx), []
        start = lyr.lines[idx][0]
        end = lyr.lines[idx + 1][0] if idx + 1 < len(lyr.lines) else start + 6000
        if ms - start > HOLD_MS:
            return (pb.track_id, idx, "held"), []
        rows = wrap(text, ctx.width - 4 * ctx.scale, f)
        most = rows_for(ctx.scale)
        if len(rows) <= most:
            return (pb.track_id, idx), rows
        count = -(-len(rows) // most)
        per = -(-len(rows) // count)  # even parts: 5 rows -> 3 + 2, not 3 + 1 + 1
        pages = [rows[i:i + per] for i in range(0, len(rows), per)]
        page = min(len(pages) - 1, int((ms - start) / max(1, end - start) * len(pages)))
        return (pb.track_id, idx, page), pages[page]

    def draw(self, frame: Image.Image, ctx: RenderContext, bottom: int, floor: int | None = None) -> None:
        """Draw onto ``frame``; the text sits on ``bottom`` (the first row below it is free).
        The dark gradient reaches down to ``floor`` (default: the panel's edge), so no bright
        strip of the cover is left under the text."""
        k, W = ctx.scale, ctx.width
        f = font_for(k)
        key, rows = self._current(ctx, f)
        if key != self._key:
            if rows != self._rows:
                self._prev, self._rows, self._since = self._rows, rows, ctx.t
            self._key = key
        dt = 0.0 if self._last_t is None else max(0.0, ctx.t - self._last_t)
        self._last_t = ctx.t
        self._scrim = approach(self._scrim, 1.0 if self._rows else 0.0, SCRIM_RATE, dt if dt < 1 else 1.0)
        if self._scrim <= 0 and not self._prev:
            return

        block = rows_for(k) * f.line_height - (f.line_height - f.cap) + f.descent  # room for the most rows
        pad = 3 * k
        fade = 8 * k
        floor = ctx.height if floor is None else floor
        top = max(0, bottom - block - pad - fade)
        height = floor - top
        if self._scrim > 0:
            mask = _scrim(W, height, fade)
            if self._scrim < 1:
                mask = mask.point(lambda v, a=self._scrim: int(v * a))
            frame.paste((0, 0, 0), (0, top, W, floor), mask)

        p = min(1.0, (ctx.t - self._since) / SLIDE_S)
        shift = 3 * k
        mask = Image.new("L", (W, bottom))  # text is clipped above ``bottom`` (the progress bar)
        draw = ImageDraw.Draw(mask)
        if p < OUT_PART and self._prev:
            q = ease(p / OUT_PART)
            self._text(draw, W, bottom, f, self._prev, 1 - q, -round(shift * q))
        if self._rows and p > IN_FROM:
            q = ease((p - IN_FROM) / (1 - IN_FROM))
            self._text(draw, W, bottom, f, self._rows, q, round(shift * (1 - q)))
        frame.paste(TEXT, (0, 0, W, bottom), mask)

    @staticmethod
    def _text(draw: ImageDraw.ImageDraw, W: int, bottom: int, f, rows: list[str], alpha: float, dy: int) -> None:
        if alpha <= 0.02:
            return
        # rows stand on the bottom, descenders (g, y) included
        y0 = bottom - len(rows) * f.line_height + (f.line_height - f.cap) - f.descent + dy
        for i, row in enumerate(rows):
            fonts.draw_centered(draw, W, y0 + i * f.line_height, row, int(255 * alpha), font=f)
