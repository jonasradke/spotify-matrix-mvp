from .ambient import AmbientScreen
from .base import RenderContext, Screen
from .clock import ClockScreen
from .countdown import CountdownScreen
from .games import GameScreen
from .mix import MixScreen
from .stats import StatsScreen
from .info import InfoScreen
from .now_playing import NowPlayingScreen
from .off import OffScreen
from .pet import PetScreen
from .system import CalibrateScreen, HelloScreen, SetupScreen, TestPatternScreen, UpdatingScreen


def default_screens() -> dict[str, Screen]:
    screens: dict[str, Screen] = {
        "off": OffScreen(),
        "clock": ClockScreen(),
        "clock_info": InfoScreen(),
        "ambient": AmbientScreen(),
        "pet": PetScreen(),
        "stats": StatsScreen(),
        "countdown": CountdownScreen(),
        "game": GameScreen(),
        "now_playing": NowPlayingScreen(),
        "setup": SetupScreen(),
        "hello": HelloScreen(),
        "test": TestPatternScreen(),
        "calibrate": CalibrateScreen(),
        "updating": UpdatingScreen(),
    }
    screens["mix"] = MixScreen(screens)
    return screens


__all__ = ["RenderContext", "Screen", "default_screens"]
