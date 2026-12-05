from PIL import Image, ImageDraw, ImageEnhance

from .. import fonts
from .base import IDLE_FPS, MOTION_FPS, Crossfade, RenderContext, Screen, approach, hex_rgb
from ..scheduler import PAUSE_GRACE_S
from .text import wrap

ART_FADE_S = 0.8  # crossfade between covers
PAUSE_DIM = 0.45  # cover brightness while paused
DIM_DOWN = (1 - PAUSE_DIM) / PAUSE_GRACE_S  # dims across the whole grace, then the clock fades in
DIM_UP = 2.0  # back to full quickly on resume
PROGRESS_STEPS = 8  # shades of the bar's last pixel: smooth, but only ~6 panel updates/s
UP_NEXT_S = 10.0  # the next song shows during the last seconds of a song
UP_NEXT_FADE_S = 0.8
LYRICS_LEAD_MS = 250  # show a line a moment early: it reads as on time
LYRICS_FADE_S = 0.3
LYRICS_ROWS = 3  # at most this many text rows over the cover
BAND_DARK = 0.3  # the cover behind text keeps this much of its brightness


class NowPlayingScreen(Screen):
    """Album art full-screen, optional smooth progress bar on the bottom row."""

    def __init__(self) -> None:
        self._fade = Crossfade(ART_FADE_S)
        self._dim = 1.0
        self._last_t: float | None = None
        self._line: tuple = ("", -1, 0)  # (track, line index, part) on screen
        self._line_since = 0.0

    def _base(self, ctx: RenderContext) -> tuple[str, Image.Image]:
        pb = ctx.state.playback
        if pb is not None and pb.art is not None:
            return pb.art_url, pb.art
        img = self.blank(ctx)
        if pb is not None:  # art still loading or missing: show the title as text
            draw = ImageDraw.Draw(img)
            f = fonts.get(ctx.scale)
            width = ctx.width - 4 * ctx.scale
            title = [(l, (255, 255, 255)) for l in wrap(pb.track, width, f)[:4]]
            artist = [(l, (150, 150, 150)) for l in wrap(pb.artist, width, f)[:2]]
            lines = title + artist
            total = len(lines) * f.line_height - (f.line_height - f.cap)
            y = max(0, (ctx.height - total) // 2)
            for i, (line, color) in enumerate(lines):
                fonts.draw_centered(draw, ctx.width, y + i * f.line_height, line, color, font=f)
            return f"text:{pb.track_id}", img
        return "empty", img

    def fps(self, ctx: RenderContext) -> float:
        pb = ctx.state.playback
        target = PAUSE_DIM if pb is not None and not pb.is_playing else 1.0
        moving = self._fade.active or abs(self._dim - target) > 1e-3
        moving = moving or ctx.t - self._line_since < LYRICS_FADE_S or self._up_next_alpha(ctx) not in (0.0, 1.0)
        return MOTION_FPS if moving else IDLE_FPS

    def render(self, ctx: RenderContext) -> Image.Image:
        key, base = self._base(ctx)
        frame = self._fade.apply(key, base, ctx.t).copy()

        pb = ctx.state.playback
        dt = 0.0 if self._last_t is None else ctx.t - self._last_t
        self._last_t = ctx.t
        target = PAUSE_DIM if pb is not None and not pb.is_playing else 1.0
        rate = DIM_DOWN if target < self._dim else DIM_UP
        self._dim = approach(self._dim, target, rate, dt) if dt < 1 else target  # jump after a long gap
        if self._dim < 0.999:
            frame = ImageEnhance.Brightness(frame).enhance(self._dim)

        display = ctx.settings.display
        if pb is not None:
            nxt = self._up_next_alpha(ctx)
            if nxt > 0:
                self._draw_up_next(frame, ctx, nxt)
            elif display.lyrics:
                self._draw_lyrics(frame, ctx)
        if pb is not None and display.show_progress and pb.duration_ms > 0:
            color = pb.accent if (display.progress_use_accent and pb.accent) else hex_rgb(display.progress_color)
            self._draw_progress(frame, pb.progress_at(ctx.t) / pb.duration_ms, color, ctx.scale)
        return frame

    # --- next song --------------------------------------------------------------------------

    @staticmethod
    def _up_next_alpha(ctx: RenderContext) -> float:
        pb, nxt = ctx.state.playback, ctx.state.up_next
        if (not ctx.settings.display.up_next or pb is None or not pb.is_playing or not pb.duration_ms
                or nxt is None or nxt.after != pb.track_id or not nxt.track):
            return 0.0
        into = UP_NEXT_S - (pb.duration_ms - pb.progress_at(ctx.t)) / 1000
        return max(0.0, min(1.0, into / UP_NEXT_FADE_S))

    def _draw_up_next(self, frame: Image.Image, ctx: RenderContext, alpha: float) -> None:
        nxt = ctx.state.up_next
        k, W, H = ctx.scale, ctx.width, ctx.height
        size = max(13, W // 5)
        pad = 2 * k
        band = size + 2 * pad
        top = H - k * int(ctx.settings.display.show_progress) - band
        _darken(frame, top, band, 1 - (1 - BAND_DARK * 0.6) * alpha)
        card = Image.new("RGB", (W, band))
        if nxt.art is not None:
            card.paste(nxt.art if nxt.art.width == size else nxt.art.resize((size, size)), (pad, pad))
        draw = ImageDraw.Draw(card)
        small = fonts.get(1)
        x = pad * 2 + size
        width = W - x - pad
        label_y = pad
        label = "Als Nächstes" if fonts.text_width("Als Nächstes", font=small) <= width else "Danach"
        fonts.draw_text(draw, (x, label_y), label, (150, 150, 150), font=small)
        title = _clip(nxt.track, width, small)
        artist = _clip(nxt.artist, width, small)
        y = label_y + small.line_height
        fonts.draw_text(draw, (x, y), title, (255, 255, 255), font=small)
        if y + small.line_height + small.cap <= band:
            fonts.draw_text(draw, (x, y + small.line_height), artist, (170, 170, 170), font=small)
        region = frame.crop((0, top, W, top + band))
        mask = Image.new("L", (W, band), int(255 * alpha))
        black = Image.new("L", (W, band), 0)
        # only the card's lit pixels cover the darkened cover
        lit = card.convert("L").point(lambda v: 255 if v else 0)
        region.paste(card, (0, 0), Image.composite(mask, black, lit))
        frame.paste(region, (0, top))

    # --- lyrics -------------------------------------------------------------------------------

    def _draw_lyrics(self, frame: Image.Image, ctx: RenderContext) -> None:
        pb, lyr = ctx.state.playback, ctx.state.lyrics
        if lyr is None or lyr.track_id != pb.track_id or not lyr.lines:
            return
        ms = pb.progress_at(ctx.t) + LYRICS_LEAD_MS
        idx, text = lyr.line_at(ms)
        if not text:
            self._line = (pb.track_id, idx, 0)
            return
        k, W, H = ctx.scale, ctx.width, ctx.height
        f, rows = _lyrics_font(text, W - 4 * k, k)
        lines = rows[:LYRICS_ROWS]
        if len(rows) > LYRICS_ROWS:  # a very long line: show it in parts over the time it is sung
            start = lyr.lines[idx][0]
            end = lyr.lines[idx + 1][0] if idx + 1 < len(lyr.lines) else start + 6000
            pages = [rows[i:i + LYRICS_ROWS] for i in range(0, len(rows), LYRICS_ROWS)]
            page = min(len(pages) - 1, int((ms - start) / max(1, end - start) * len(pages)))
            lines = pages[page]
        else:
            page = 0
        if (pb.track_id, idx, page) != self._line:
            self._line, self._line_since = (pb.track_id, idx, page), ctx.t
        gap = f.line_height - f.cap
        band = len(lines) * f.line_height - gap + 4 * k
        top = H - k * int(ctx.settings.display.show_progress) - band
        _darken(frame, top, band, BAND_DARK)
        a = min(1.0, (ctx.t - self._line_since) / LYRICS_FADE_S)
        color = tuple(int(c * a) for c in (255, 255, 255))
        draw = ImageDraw.Draw(frame)
        for i, line in enumerate(lines):
            fonts.draw_centered(draw, W, top + 2 * k + i * f.line_height, line, color, font=f)

    @staticmethod
    def _draw_progress(img: Image.Image, fraction: float, color: tuple[int, int, int], thickness: int = 1) -> None:
        w = img.width
        exact = max(0.0, min(1.0, fraction)) * w
        full = int(exact)
        px = img.load()
        for y in range(img.height - thickness, img.height):
            for x in range(full):
                px[x, y] = color
            if full < w:  # partially lit last pixel -> sub-pixel smooth movement
                part = round((exact - full) * PROGRESS_STEPS) / PROGRESS_STEPS
                bg = px[full, y]
                px[full, y] = tuple(int(b + (c - b) * part) for b, c in zip(bg, color))


def _darken(img: Image.Image, top: int, height: int, keep: float) -> None:
    """Dim a full-width band so text on it reads; the top row fades in for a soft edge."""
    top = max(0, top)
    region = img.crop((0, top, img.width, top + height))
    img.paste(ImageEnhance.Brightness(region).enhance(keep), (0, top))


def _clip(text: str, width: int, f) -> str:
    if fonts.text_width(text, font=f) <= width:
        return text
    while text and fonts.text_width(text + "..", font=f) > width:
        text = text[:-1]
    return text.rstrip() + ".."


def _lyrics_font(text: str, width: int, k: int):
    """The largest font (capitals up to 6 px on 64 px, 9 px on 128 px) in which the line takes
    at most two rows, else the smallest; returns all rows (the caller pages through them)."""
    sizes = sorted(fonts.family(fonts.active()).values(), key=lambda f: f.cap)
    fitting = [f for f in sizes if f.cap <= (6 if k == 1 else 9)] or sizes[:1]
    for f in reversed(fitting):
        lines = wrap(text, width, f)
        if len(lines) <= 2:
            return f, lines
    return fitting[0], wrap(text, width, fitting[0])
