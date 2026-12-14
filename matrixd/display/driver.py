"""Output drivers: the real LED matrix (Pi) and an in-memory emulator (PC / preview).

Both take finished RGB frames from the compositor. ``show`` may block (the hardware
driver waits for vsync), so the compositor calls it from a worker thread.
"""

from __future__ import annotations

import asyncio
import math
import threading
from typing import Protocol

from PIL import Image

from ..config import MatrixSettings


def reverse_bands(frame: Image.Image, band: int) -> Image.Image:
    """Reverse the order of horizontal bands of ``band`` rows (one band per output).

    Used when the panel rows are wired to the outputs bottom-up.
    """
    out = Image.new(frame.mode, frame.size)
    n = frame.height // band
    for i in range(n):
        out.paste(frame.crop((0, i * band, frame.width, (i + 1) * band)), (0, (n - 1 - i) * band))
    return out


class PanelGains:
    """Per-panel colour correction: each panel's pixels scaled by its own [r, g, b] percent.

    Panels from different production batches differ in brightness and white point. The
    correction is applied to the frame just before it goes out, so the live preview still
    shows the picture as intended.
    """

    def __init__(self, panel_w: int, panel_h: int):
        self.panel_w, self.panel_h = panel_w, panel_h
        self._gains: tuple = ()
        self._white: tuple = (100, 100, 100)
        self._white_lut: list[int] | None = None
        self._luts: list[tuple[int, list[int]]] = []  # (panel index, RGB lookup table)

    def set(self, gains: list) -> None:
        key = tuple(tuple(g) for g in gains)
        if key == self._gains:
            return
        self._gains = key
        self._build()

    def set_white(self, white: tuple) -> None:
        """A white balance for all panels, [r, g, b] percent, on top of each panel's gains."""
        white = tuple(white)
        if white != self._white:
            self._white = white
            self._build()

    def _build(self) -> None:
        w = self._white
        self._white_lut = None if w == (100, 100, 100) else [v * c // 100 for c in w for v in range(256)]
        self._luts = []
        for i, g in enumerate(self._gains):
            if tuple(g) == (100, 100, 100):
                continue
            lut = [v * c * cw // 10000 for c, cw in zip(g, w) for v in range(256)]
            self._luts.append((i, lut))

    def apply(self, frame: Image.Image) -> Image.Image:
        if not self._luts:
            return frame.point(self._white_lut) if self._white_lut else frame
        pw, ph = self.panel_w, self.panel_h
        per_row = max(1, frame.width // pw)
        out = frame.point(self._white_lut) if self._white_lut else frame.copy()
        for i, lut in self._luts:
            x, y = (i % per_row) * pw, (i // per_row) * ph
            if y >= frame.height:
                continue
            box = (x, y, x + pw, y + ph)
            out.paste(frame.crop(box).point(lut), box)
        return out


WHITE_DIM_AT, WHITE_BRIGHT_AT = 10, 100  # brightness % where each white balance holds fully


def white_at(brightness: int, dim: list, bright: list) -> tuple[int, int, int]:
    """The white balance for a brightness: ``dim`` up to 10 %, ``bright`` at 100 %, blended
    in between on a log scale (the eye and the LEDs' drift both follow ratios, not steps)."""
    b = max(WHITE_DIM_AT, min(WHITE_BRIGHT_AT, brightness))
    f = math.log(b / WHITE_DIM_AT) / math.log(WHITE_BRIGHT_AT / WHITE_DIM_AT)
    return tuple(round(d + (h - d) * f) for d, h in zip(dim, bright))


class Driver(Protocol):
    width: int
    height: int

    def show(self, frame: Image.Image, brightness: int) -> None: ...
    def clear(self) -> None: ...
    def close(self) -> None: ...


class EmulatorDriver:
    """Keeps the latest frame in memory and wakes up waiting viewers.

    Brightness is applied to the pixels so the preview looks like the panel.
    ``show`` only stores the frame; the RGB bytes are made when a viewer asks for
    them, so the preview costs nothing while nobody watches.
    """

    def __init__(self, width: int = 64, height: int = 64):
        self.width = width
        self.height = height
        self._lock = threading.Lock()
        self._pending: tuple[Image.Image, int] | None = None
        self._frame = bytes(width * height * 3)
        self._seq = 0
        self._loop: asyncio.AbstractEventLoop | None = None
        self._event: asyncio.Event | None = None
        self._luts: dict[int, list[int]] = {}

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop
        self._event = asyncio.Event()

    def show(self, frame: Image.Image, brightness: int) -> None:
        with self._lock:
            self._pending = (frame, max(0, min(100, brightness)))
            self._seq += 1
        if self._loop and self._event:
            self._loop.call_soon_threadsafe(self._event.set)

    def _lut(self, brightness: int) -> list[int]:
        lut = self._luts.get(brightness)
        if lut is None:
            # LEDs look much brighter to the eye than their duty cycle: a screen shows low
            # brightness perceptually (8 % -> about 40 %), so the preview is not near-black at night
            f = (brightness / 100) ** 0.4
            lut = self._luts[brightness] = [int(v * f) for v in range(256)] * 3
        return lut

    def clear(self) -> None:
        self.show(Image.new("RGB", (self.width, self.height)), 100)

    def set_panel_gains(self, gains: list) -> None:
        pass  # the preview shows the picture as intended

    def close(self) -> None:
        pass

    def snapshot(self) -> tuple[int, bytes]:
        with self._lock:
            if self._pending is not None:
                frame, brightness = self._pending
                frame = frame.convert("RGB")
                if brightness < 100:
                    frame = frame.point(self._lut(brightness))
                self._frame = frame.tobytes()
                self._pending = None
            return self._seq, self._frame

    async def wait_for_frame(self, after_seq: int, timeout: float = 5.0) -> tuple[int, bytes]:
        """Wait until a frame newer than ``after_seq`` exists (or timeout)."""
        assert self._event is not None, "bind_loop() first"
        seq, data = self.snapshot()
        if seq != after_seq:
            return seq, data
        self._event.clear()
        try:
            await asyncio.wait_for(self._event.wait(), timeout)
        except asyncio.TimeoutError:
            pass
        return self.snapshot()


class HardwareDriver:
    """hzeller rpi-rgb-led-matrix with double buffering (SwapOnVSync)."""

    def __init__(self, cfg: MatrixSettings, drop_privileges_to: str | None = "matrix"):
        from rgbmatrix import RGBMatrix, RGBMatrixOptions  # only available on the Pi

        opts = RGBMatrixOptions()
        opts.rows = cfg.rows
        opts.cols = cfg.cols
        opts.chain_length = cfg.chain_length
        opts.parallel = cfg.parallel
        opts.hardware_mapping = cfg.hardware_mapping
        opts.gpio_slowdown = cfg.gpio_slowdown
        opts.pwm_bits = cfg.pwm_bits
        opts.pwm_lsb_nanoseconds = cfg.pwm_lsb_nanoseconds
        opts.pwm_dither_bits = cfg.pwm_dither_bits
        opts.limit_refresh_rate_hz = cfg.limit_refresh_rate_hz
        opts.show_refresh_rate = 1 if cfg.show_refresh_rate else 0
        if drop_privileges_to:
            opts.drop_privileges = True
            opts.drop_priv_user = drop_privileges_to
            opts.drop_priv_group = drop_privileges_to
        else:
            opts.drop_privileges = False

        self._matrix = RGBMatrix(options=opts)
        self._canvas = self._matrix.CreateFrameCanvas()
        self.width = self._matrix.width
        self.height = self._matrix.height
        self._band = cfg.rows if cfg.parallel_reversed and cfg.parallel > 1 else 0
        self._gains = PanelGains(cfg.cols, cfg.rows)

    def set_panel_gains(self, gains: list) -> None:
        self._gains.set(gains)

    def set_white_balance(self, dim: list, bright: list) -> None:
        self._white_pair = (dim, bright)

    def show(self, frame: Image.Image, brightness: int) -> None:
        pair = getattr(self, "_white_pair", None)
        if pair is not None:
            self._gains.set_white(white_at(brightness, *pair))
        frame = self._gains.apply(frame.convert("RGB"))
        if self._band:
            frame = reverse_bands(frame, self._band)
        self._canvas.brightness = max(1, min(100, brightness))
        self._canvas.SetImage(frame)
        self._canvas = self._matrix.SwapOnVSync(self._canvas)

    def clear(self) -> None:
        self._canvas.Clear()
        self._canvas = self._matrix.SwapOnVSync(self._canvas)

    def close(self) -> None:
        try:
            self._matrix.Clear()
        except Exception:
            pass
