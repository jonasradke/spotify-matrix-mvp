"""Decides which screen is on the panel right now. Pure function, easy to test.

Priority: updating > pairing code > calibration / test pattern / startup screen > game >
switched off > now playing > idle screen (unless quiet hours) > off.
"""

from __future__ import annotations

from datetime import datetime

from .config import Settings
from .state import AppState

SCREEN_KEYS = ("updating", "setup", "calibrate", "test", "hello", "game", "now_playing", "clock", "clock_info",
               "ambient", "pet", "mix", "stats", "countdown", "off")
PAUSE_GRACE_S = 2.0  # stay on the cover this long after pausing (no clock flash when skipping)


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
    if state.updating:
        return "updating"
    if state.pairing_code:
        return "setup"
    if monotonic < state.calibrate_until:
        return "calibrate"
    if monotonic < state.test_until:
        return "test"
    if monotonic < state.hello_until:
        return "hello"
    if state.game is not None and state.game.playing(monotonic):
        return "game"  # a game started from the phone wins over everything but the system screens
    if state.switched_off:
        return "off"
    pb = state.playback
    # Short grace period after pausing, so skipping tracks does not flash the clock.
    if pb and (pb.is_playing or (pb.last_playing and monotonic - pb.last_playing < PAUSE_GRACE_S)):
        return "now_playing"
    idle = settings.idle
    if idle.mode == "off" or in_quiet_hours(idle.quiet_start, idle.quiet_end, now):
        return "off"
    return idle.mode
