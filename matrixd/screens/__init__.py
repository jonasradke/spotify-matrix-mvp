from .base import RenderContext, Screen
from .clock import ClockDateScreen, ClockScreen
from .message import MessageScreen
from .off import OffScreen


def default_screens() -> dict[str, Screen]:
    return {
        "off": OffScreen(),
        "clock": ClockScreen(),
        "clock_date": ClockDateScreen(),
        "message": MessageScreen(),
    }


__all__ = ["RenderContext", "Screen", "default_screens"]
