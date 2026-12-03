from PIL import Image, ImageDraw

from .. import fonts
from .base import RenderContext, Screen, hex_rgb

LINE_H = fonts.HEIGHT + 2
SCROLL_PX_PER_S = 8
SCROLL_PAUSE_S = 1.5


def wrap(text: str, width: int, scale: int = 1) -> list[str]:
    """Word-wrap to the pixel width; words longer than a line are split."""
    width //= scale
    lines: list[str] = []
    for paragraph in text.splitlines() or [""]:
        line = ""
        for word in paragraph.split():
            while fonts.text_width(word) > width:  # hard-break long words
                cut = len(word)
                while cut > 1 and fonts.text_width(word[:cut]) > width:
                    cut -= 1
                if line:
                    lines.append(line)
                    line = ""
                lines.append(word[:cut])
                word = word[cut:]
            candidate = f"{line} {word}" if line else word
            if fonts.text_width(candidate) <= width:
                line = candidate
            else:
                lines.append(line)
                line = word
        lines.append(line)
    return lines


class MessageScreen(Screen):
    """Centered multi-line text; scrolls vertically if it does not fit."""

    def __init__(self) -> None:
        self._cache: tuple[str, list[str]] | None = None
        self._started: float | None = None

    def render(self, ctx: RenderContext) -> Image.Image:
        img = self.blank(ctx)
        msg = ctx.state.message
        if not msg:
            self._started = None
            return img
        if self._cache is None or self._cache[0] != msg.text:
            self._cache = (msg.text, wrap(msg.text.upper(), ctx.width - 2, ctx.scale))
            self._started = ctx.t
        lines = self._cache[1]
        draw = ImageDraw.Draw(img)
        color = hex_rgb(msg.color)
        k = ctx.scale
        line_h = LINE_H * k
        total = len(lines) * line_h - 2 * k
        if total <= ctx.height:
            y = (ctx.height - total) // 2
        else:
            overflow = total - ctx.height
            started = ctx.t if self._started is None else self._started
            elapsed = max(0.0, ctx.t - started - SCROLL_PAUSE_S)
            # scroll down, pause, scroll back up (ping-pong)
            speed = SCROLL_PX_PER_S * k
            span = overflow / speed
            phase = elapsed % (2 * span + 2 * SCROLL_PAUSE_S)
            if phase < span:
                y = -int(phase * speed)
            elif phase < span + SCROLL_PAUSE_S:
                y = -overflow
            elif phase < 2 * span + SCROLL_PAUSE_S:
                y = -overflow + int((phase - span - SCROLL_PAUSE_S) * speed)
            else:
                y = 0
        for i, line in enumerate(lines):
            fonts.draw_centered(draw, ctx.width, y + i * line_h, line, color, scale=k)
        return img
