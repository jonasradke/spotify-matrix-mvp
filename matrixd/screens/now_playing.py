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


class NowPlayingScreen(Screen):
    """Album art full-screen, optional smooth progress bar on the bottom row."""

    def __init__(self) -> None:
        self._fade = Crossfade(ART_FADE_S)
        self._dim = 1.0
        self._last_t: float | None = None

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
        if pb is not None and display.show_progress and pb.duration_ms > 0:
            color = pb.accent if (display.progress_use_accent and pb.accent) else hex_rgb(display.progress_color)
            self._draw_progress(frame, pb.progress_at(ctx.t) / pb.duration_ms, color, ctx.scale)
        return frame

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
