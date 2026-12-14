"""The render loop: picks a screen, renders it, crossfades on changes, pushes frames.

Runs at a fixed frame rate on the asyncio loop. Rendering a 64x64 frame takes well
under a millisecond; the (possibly blocking) driver call runs in a worker thread,
so network code never stalls the display and vice versa.
"""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime
from typing import Callable

from PIL import Image

from .. import fonts
from ..brightness import AutoBrightness
from ..config import SettingsStore
from ..scheduler import choose_screen
from ..screens import RenderContext, Screen
from ..screens.base import MOTION_FPS, approach, ease
from ..screens.toast import draw as draw_toast
from ..state import AppState
from .driver import Driver

log = logging.getLogger(__name__)

FADE_SECONDS = 0.6  # crossfade between screens (eased)
BRIGHTNESS_RATE = 120.0  # percent per second: brightness changes glide instead of jumping
AUTO_RATE = 8.0  # the automatic glides slowly, so a light switched on does not make the panel jump


class Compositor:
    def __init__(
        self,
        driver: Driver,
        store: SettingsStore,
        state: AppState,
        screens: dict[str, Screen],
        fps: int = 30,
        clock: Callable[[], datetime] = datetime.now,
    ):
        self.driver = driver
        self.store = store
        self.state = state
        self.screens = screens
        self.fps = fps
        self.clock = clock
        self.current_key: str | None = None
        self._last_frame: Image.Image | None = None
        self._fade_from: Image.Image | None = None
        self._fade_start = 0.0
        self._last_pushed: tuple[bytes, int] | None = None
        self._stop = asyncio.Event()
        self.frames_rendered = 0
        self._brightness: float | None = None
        self._bri_t = 0.0
        self.auto = AutoBrightness(store, state, clock=clock)
        self.wanted_fps = float(fps)
        for fam in fonts.FAMILIES:  # load the fonts now, not on the first clock frame
            fonts.family(fam)

    def stop(self) -> None:
        self._stop.set()

    def render_frame(self, t: float) -> Image.Image:
        """Render one composed frame at monotonic time ``t`` (no I/O)."""
        settings = self.store.current
        now = self.clock()
        key = choose_screen(settings, self.state, now, t)
        if key not in self.screens:
            key = "off"
        if key != self.current_key:
            log.info("screen: %s -> %s", self.current_key, key)
            if self._last_frame is not None:
                self._fade_from = self._last_frame
                self._fade_start = t
            self.current_key = key
        fonts.use(settings.display.font)
        ctx = RenderContext(self.driver.width, self.driver.height, now, t, settings, self.state)
        frame = self.screens[key].render(ctx)
        if self._fade_from is not None:
            alpha = (t - self._fade_start) / FADE_SECONDS
            if alpha >= 1:
                self._fade_from = None
            else:
                frame = Image.blend(self._fade_from, frame, ease(alpha))
        self._last_frame = frame
        toast = self.state.toast
        if toast is not None:  # drawn over the result, so screen fades underneath stay smooth
            if t >= toast.until:
                self.state.toast = toast = None
            else:
                frame = draw_toast(frame, ctx, toast)
        self.frames_rendered += 1
        busy = toast is not None or self._fade_from is not None or (
            self._brightness is not None and abs(self._brightness - self.auto.target(t)) > 0.5)
        self.wanted_fps = min(self.fps, MOTION_FPS if busy else self.screens[key].fps(ctx))
        return frame

    def brightness_at(self, t: float) -> int:
        """The panel brightness, gliding toward the setting or the automatic's value."""
        target = float(self.auto.target(t))
        if self._brightness is None:
            self._brightness = target
        else:
            rate = AUTO_RATE if self.auto.active else BRIGHTNESS_RATE
            self._brightness = approach(self._brightness, target, rate, t - self._bri_t)
        self._bri_t = t
        return round(self._brightness)

    async def run(self) -> None:
        next_tick = time.monotonic()
        while not self._stop.is_set():
            t = time.monotonic()
            try:
                frame = self.render_frame(t)
                brightness = self.brightness_at(t)
                gains = self.store.current.display.panel_gains
                set_gains = getattr(self.driver, "set_panel_gains", None)
                if set_gains is not None:
                    set_gains(gains)
                d = self.store.current.display
                set_white = getattr(self.driver, "set_white_balance", None)
                if set_white is not None:
                    set_white(d.white_dim, d.white_bright)
                key = (frame.tobytes(), brightness, str(gains), str(d.white_dim), str(d.white_bright))
                if key != self._last_pushed:  # unchanged frames stay on the panel as-is
                    await asyncio.to_thread(self.driver.show, frame, brightness)
                    self._last_pushed = key
            except Exception:
                log.exception("render failed")
            period = 1 / max(1.0, self.wanted_fps)  # as fast as the screen needs, no faster
            next_tick += period
            delay = next_tick - time.monotonic()
            if delay < -period:  # fell behind (e.g. suspended): resync instead of bursting
                next_tick = time.monotonic()
                delay = 0
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=max(0.0, delay))
            except asyncio.TimeoutError:
                pass
        await asyncio.to_thread(self.driver.clear)
