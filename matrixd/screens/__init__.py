from .base import RenderContext, Screen
from .clock import ClockDateScreen, ClockScreen
from .message import MessageScreen
from .now_playing import NowPlayingScreen
from .off import OffScreen
from .system import SetupScreen, UpdatingScreen


def default_screens() -> dict[str, Screen]:
    return {
        "off": OffScreen(),
        "clock": ClockScreen(),
        "clock_date": ClockDateScreen(),
        "message": MessageScreen(),
        "now_playing": NowPlayingScreen(),
        "setup": SetupScreen(),
        "updating": UpdatingScreen(),
    }


__all__ = ["RenderContext", "Screen", "default_screens"]
