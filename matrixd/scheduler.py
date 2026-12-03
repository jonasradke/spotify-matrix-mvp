"""Decides which screen is on the panel right now. Pure function, easy to test.

Priority: message > now playing > idle screen (unless quiet hours) > off.
"""

from __future__ import annotations

from datetime import datetime

from .config import Settings
from .state import AppState

SCREEN_KEYS = ("message", "now_playing", "clock", "clock_date", "off")


def _minutes(hhmm: str) -> int:
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def in_quiet_hours(start: str, end: str, now: datetime) -> bool:
    """True if ``now`` is inside [start, end). Works across midnight; equal = never."""
    s, e = _minutes(start), _minutes(end)
    if s == e:
        return False
    n = now.hour * 60 + now.minute
    return s <= n < e if s < e else (n >= s or n < e)


def choose_screen(settings: Settings, state: AppState, now: datetime, monotonic: float) -> str:
    if state.message and state.message.until > monotonic:
        return "message"
    if state.force_mode in ("clock", "clock_date", "off"):
        return state.force_mode
    if state.playback and state.playback.is_playing:
        return "now_playing"
    idle = settings.idle
    if idle.mode == "off" or in_quiet_hours(idle.quiet_start, idle.quiet_end, now):
        return "off"
    return idle.mode
