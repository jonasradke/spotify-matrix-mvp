from datetime import datetime

import pytest

from matrixd.config import Settings
from matrixd.scheduler import choose_screen, in_quiet_hours
from matrixd.state import AppState, Playback


def at(hhmm: str) -> datetime:
    h, m = map(int, hhmm.split(":"))
    return datetime(2026, 12, 3, h, m)


@pytest.mark.parametrize("start,end,now,expected", [
    ("00:00", "00:00", "03:00", False),  # equal = disabled
    ("01:00", "06:00", "03:00", True),
    ("01:00", "06:00", "06:00", False),  # end is exclusive
    ("23:00", "07:00", "23:30", True),  # across midnight
    ("23:00", "07:00", "06:59", True),
    ("23:00", "07:00", "12:00", False),
])
def test_quiet_hours(start, end, now, expected):
    assert in_quiet_hours(start, end, at(now)) is expected


def test_priority_order():
    s = Settings()
    st = AppState()
    assert choose_screen(s, st, at("12:00"), 0) == "clock"
    st.playback = Playback(is_playing=True)
    assert choose_screen(s, st, at("12:00"), 0) == "now_playing"


def test_quiet_hours_blank_idle_but_not_music():
    s = Settings().merged({"idle": {"quiet_start": "23:00", "quiet_end": "07:00"}})
    st = AppState()
    assert choose_screen(s, st, at("02:00"), 0) == "off"
    st.playback = Playback(is_playing=True)
    assert choose_screen(s, st, at("02:00"), 0) == "now_playing"


def test_switched_off_overrides_music():
    st = AppState(playback=Playback(is_playing=True), switched_off=True)
    assert choose_screen(Settings(), st, at("12:00"), 0) == "off"
