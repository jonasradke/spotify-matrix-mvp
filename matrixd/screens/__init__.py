from .ambient import AmbientScreen
from .base import RenderContext, Screen
from .clock import ClockScreen
from .info import InfoScreen
from .now_playing import NowPlayingScreen
from .off import OffScreen
from .system import CalibrateScreen, HelloScreen, SetupScreen, TestPatternScreen, UpdatingScreen


def default_screens() -> dict[str, Screen]:
    return {
        "off": OffScreen(),
        "clock": ClockScreen(),
        "clock_info": InfoScreen(),
        "ambient": AmbientScreen(),
        "now_playing": NowPlayingScreen(),
        "setup": SetupScreen(),
        "hello": HelloScreen(),
        "test": TestPatternScreen(),
        "calibrate": CalibrateScreen(),
        "updating": UpdatingScreen(),
    }


__all__ = ["RenderContext", "Screen", "default_screens"]
