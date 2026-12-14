import logging
import time
from typing import Callable, Optional

from PIL import Image

log = logging.getLogger(__name__)


class TeeDriver:
    """Sends every frame to the live preview and to the real panel.

    The preview always gets the frame first, and an error on the panel never stops
    the preview: the web UI keeps showing what the panel should show.
    """

    def __init__(self, primary, mirror, on_error: Optional[Callable[[str], None]] = None):
        self.primary = primary
        self.mirror = mirror
        self.width = primary.width
        self.height = primary.height
        self.on_error = on_error
        self.errors = 0
        self._logged_at = 0.0

    def _panel(self, call, *args) -> None:
        try:
            call(*args)
        except Exception as e:
            self.errors += 1
            now = time.monotonic()
            if now - self._logged_at > 60:  # one log line a minute, not 30 a second
                self._logged_at = now
                log.exception("panel output failed (%d times)", self.errors)
                if self.on_error:
                    self.on_error(f"Die Matrix meldet einen Fehler: {e}")

    def show(self, frame: Image.Image, brightness: int) -> None:
        self.mirror.show(frame, brightness)
        self._panel(self.primary.show, frame, brightness)

    def set_panel_gains(self, gains: list) -> None:
        self._panel(self.primary.set_panel_gains, gains)

    def set_white_balance(self, dim: list, bright: list) -> None:
        set_white = getattr(self.primary, "set_white_balance", None)
        if set_white is not None:
            self._panel(set_white, dim, bright)

    def clear(self) -> None:
        self.mirror.clear()
        self._panel(self.primary.clear)

    def close(self) -> None:
        self.mirror.close()
        self._panel(self.primary.close)
