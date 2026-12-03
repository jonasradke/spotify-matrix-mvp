from PIL import Image, ImageDraw, ImageEnhance

from .. import fonts
from .base import RenderContext, Screen, hex_rgb
from .message import LINE_H, wrap

ART_FADE_S = 0.5


class NowPlayingScreen(Screen):
    """Album art full-screen, optional smooth progress bar on the bottom row."""

    def __init__(self) -> None:
        self._shown_key: str | None = None
        self._shown_img: Image.Image | None = None
        self._prev_img: Image.Image | None = None
        self._changed_at = 0.0

    def _base(self, ctx: RenderContext) -> tuple[str, Image.Image]:
        pb = ctx.state.playback
        if pb is not None and pb.art is not None:
            return pb.art_url, pb.art
        img = self.blank(ctx)
        if pb is not None:  # art still loading or missing: show the title as text
            draw = ImageDraw.Draw(img)
            k = ctx.scale
            title = [(l, (255, 255, 255)) for l in wrap(pb.track.upper(), ctx.width - 2, k)[:4]]
            artist = [(l, (150, 150, 150)) for l in wrap(pb.artist.upper(), ctx.width - 2, k)[:2]]
            lines = title + artist
            line_h = LINE_H * k
            y = max(0, (ctx.height - (len(lines) * line_h - 2 * k)) // 2)
            for i, (line, color) in enumerate(lines):
                fonts.draw_centered(draw, ctx.width, y + i * line_h, line, color, scale=k)
            return f"text:{pb.track_id}", img
        return "empty", img

    def render(self, ctx: RenderContext) -> Image.Image:
        key, base = self._base(ctx)
        if key != self._shown_key:
            self._prev_img = self._shown_img
            self._shown_key, self._changed_at = key, ctx.t
        self._shown_img = base

        frame = base.copy()
        if self._prev_img is not None:
            alpha = (ctx.t - self._changed_at) / ART_FADE_S
            if alpha < 1:
                frame = Image.blend(self._prev_img, frame, max(0.0, alpha))
            else:
                self._prev_img = None

        pb = ctx.state.playback
        if pb is not None and not pb.is_playing:
            frame = ImageEnhance.Brightness(frame).enhance(0.45)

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
                part = exact - full
                bg = px[full, y]
                px[full, y] = tuple(int(b + (c - b) * part) for b, c in zip(bg, color))
