from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from PIL import Image

from ..config import Settings
from ..state import AppState


@dataclass
class RenderContext:
    width: int
    height: int
    now: datetime  # wall clock (local time)
    t: float  # monotonic seconds, for animations
    settings: Settings
    state: AppState

    @property
    def scale(self) -> int:
        """1 on a 64 px panel, 2 on 128 px: multiply font and line sizes by this."""
        return max(1, min(self.width, self.height) // 64)


def hex_rgb(value: str) -> tuple[int, int, int]:
    v = value.lstrip("#")
    return int(v[0:2], 16), int(v[2:4], 16), int(v[4:6], 16)


def dim(rgb: tuple[int, int, int], factor: float, floor: int = 0) -> tuple[int, int, int]:
    return tuple(max(floor, int(c * factor)) for c in rgb)  # type: ignore[return-value]


IDLE_FPS = 10.0  # static content: checked this often, so changes still show within 0.1 s
MOTION_FPS = 30.0  # fades, dimming, animations


class Screen:
    """A screen renders one full frame per call. Keep it cheap: up to 30 calls a second."""

    def render(self, ctx: RenderContext) -> Image.Image:
        raise NotImplementedError

    def fps(self, ctx: RenderContext) -> float:
        """How often this screen needs a new frame right now (asked after each render)."""
        return IDLE_FPS

    @staticmethod
    def blank(ctx: RenderContext) -> Image.Image:
        return Image.new("RGB", (ctx.width, ctx.height))


def ease(x: float) -> float:
    """Smoothstep 0..1: starts and ends gently, so fades have no hard edges."""
    x = max(0.0, min(1.0, x))
    return x * x * (3 - 2 * x)


class Crossfade:
    """Blends from the previous content to the new one whenever ``key`` changes."""

    def __init__(self, seconds: float) -> None:
        self.seconds = seconds
        self._key: object = None
        self._shown: Image.Image | None = None
        self._prev: Image.Image | None = None
        self._since = 0.0
        self._last_t: float | None = None

    @property
    def active(self) -> bool:
        return self._prev is not None

    def apply(self, key: object, img: Image.Image, t: float) -> Image.Image:
        if self._last_t is not None and t - self._last_t > 0.5:
            self._shown = self._prev = None  # was not on screen: start fresh, no fade from stale content
        self._last_t = t
        if key != self._key:
            if self._shown is not None:
                self._prev = self._shown  # mid-fade: continue from what was on screen
            self._key, self._since = key, t
        out = img
        if self._prev is not None:
            a = (t - self._since) / self.seconds
            if a >= 1 or self._prev.size != img.size:
                self._prev = None
            else:
                out = Image.blend(self._prev, img, ease(a))
        self._shown = out
        return out


def approach(current: float, target: float, rate: float, dt: float) -> float:
    """Move ``current`` toward ``target`` by at most ``rate * dt`` (for smooth dimming)."""
    step = rate * max(0.0, dt)
    return target if abs(target - current) <= step else current + step * (1 if target > current else -1)
