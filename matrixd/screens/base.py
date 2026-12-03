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


def hex_rgb(value: str) -> tuple[int, int, int]:
    v = value.lstrip("#")
    return int(v[0:2], 16), int(v[2:4], 16), int(v[4:6], 16)


def dim(rgb: tuple[int, int, int], factor: float, floor: int = 0) -> tuple[int, int, int]:
    return tuple(max(floor, int(c * factor)) for c in rgb)  # type: ignore[return-value]


class Screen:
    """A screen renders one full frame per call. Keep it cheap: it runs at 30 fps."""

    def render(self, ctx: RenderContext) -> Image.Image:
        raise NotImplementedError

    @staticmethod
    def blank(ctx: RenderContext) -> Image.Image:
        return Image.new("RGB", (ctx.width, ctx.height))
