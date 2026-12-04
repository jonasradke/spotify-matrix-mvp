from .base import RenderContext, Screen
from .clock import ClockDateScreen, ClockScreen
from .now_playing import NowPlayingScreen
from .off import OffScreen
from .system import CalibrateScreen, HelloScreen, SetupScreen, TestPatternScreen, UpdatingScreen


def default_screens() -> dict[str, Screen]:
    return {
        "off": OffScreen(),
        "clock": ClockScreen(),
        "clock_date": ClockDateScreen(),
        "now_playing": NowPlayingScreen(),
        "setup": SetupScreen(),
        "hello": HelloScreen(),
        "test": TestPatternScreen(),
        "calibrate": CalibrateScreen(),
        "updating": UpdatingScreen(),
    }


__all__ = ["RenderContext", "Screen", "default_screens"]
