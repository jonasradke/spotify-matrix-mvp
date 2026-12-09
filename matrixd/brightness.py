"""Automatic brightness: bright by day, dim in a dark room, never blinding at night.

Inputs, best first:
  1. Home Assistant (MQTT ``info/set`` part "light"): ``lux`` = the light sensor in the room
     (if it fails: outdoor light times how far the blinds are open) and ``room`` = how bright
     the room lights are, 0..1.
  2. Without Home Assistant: the sun's height for the time and place (settings
     system.latitude/longitude, else the place Home Assistant sends, else central Germany), dimmed by the weather condition when
     Home Assistant sends one.
The brighter of daylight and room light wins, between display.auto_min and auto_max.
Changing the brightness by hand pauses the automatic for an hour.
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass
from datetime import datetime, timezone

from .config import SettingsStore
from .sources.rain import where
from .state import AppState

PAUSE_S = 3600.0  # a brightness set by hand holds this long
DEFAULT_PLACE = (51.0, 10.0)  # central Germany, if no place is set
# log10(lux + 1) -> brightness %
# A dim room stays low: about 15 % at 10 lx, 36 % at 100 lx (a dark winter morning was too bright).
CURVE = ((0.0, 8.0), (1.0, 15.0), (2.0, 36.0), (3.0, 72.0), (3.5, 100.0))
# how much of the clear-sky daylight a weather condition lets through
WEATHER_FACTOR = {"sunny": 1.0, "clear-night": 1.0, "partlycloudy": 0.6, "cloudy": 0.35, "windy": 0.8,
                  "windy-variant": 0.5, "fog": 0.25, "rainy": 0.25, "pouring": 0.15, "snowy": 0.3,
                  "snowy-rainy": 0.2, "hail": 0.2, "lightning": 0.15, "lightning-rainy": 0.12}
INDOOR = 0.03  # share of outdoor daylight that reaches a room through a window


def sun_elevation(lat: float, lon: float, when: datetime) -> float:
    """Height of the sun above the horizon in degrees (NOAA approximation, ±0.5°)."""
    when = when.astimezone(timezone.utc)
    day = when.timetuple().tm_yday
    hour = when.hour + when.minute / 60 + when.second / 3600
    g = 2 * math.pi / 365 * (day - 1 + (hour - 12) / 24)
    decl = (0.006918 - 0.399912 * math.cos(g) + 0.070257 * math.sin(g) - 0.006758 * math.cos(2 * g)
            + 0.000907 * math.sin(2 * g) - 0.002697 * math.cos(3 * g) + 0.00148 * math.sin(3 * g))
    eqtime = 229.18 * (0.000075 + 0.001868 * math.cos(g) - 0.032077 * math.sin(g)
                       - 0.014615 * math.cos(2 * g) - 0.040849 * math.sin(2 * g))
    solar_min = hour * 60 + eqtime + 4 * lon
    ha = math.radians(solar_min / 4 - 180)
    la = math.radians(lat)
    cos_zen = math.sin(la) * math.sin(decl) + math.cos(la) * math.cos(decl) * math.cos(ha)
    return 90 - math.degrees(math.acos(max(-1.0, min(1.0, cos_zen))))


def clear_sky_lux(elevation: float) -> float:
    """Outdoor daylight under a clear sky: about 400 lx at sunrise, 100 000 lx at noon in summer."""
    if elevation <= -6:
        return 0.0
    if elevation <= 0:  # civil twilight: 1 lx .. 400 lx
        return 10 ** ((elevation + 6) / 6 * math.log10(400))
    return 400 + 110000 * math.sin(math.radians(elevation)) ** 1.3


def curve(lux: float) -> float:
    lg = math.log10(max(0.0, lux) + 1)
    for (x0, y0), (x1, y1) in zip(CURVE, CURVE[1:]):
        if lg < x1:
            return y0 + (y1 - y0) * (lg - x0) / (x1 - x0)
    return CURVE[-1][1]


def room_brightness(room: float) -> float:
    """Brightness that suits the room lights (0..1): 15 % barely lit .. 70 % fully lit."""
    return 15 + 55 * max(0.0, min(1.0, room)) ** 1.3 if room > 0 else 0.0


@dataclass
class Reading:
    target: int  # brightness the automatic wants, %
    source: str  # "ha" (Home Assistant light data) | "sun" (time, place and weather)
    lux: float  # daylight in the room used for it


def compute(settings, state: AppState, now: datetime, mono: float) -> Reading:
    d = settings.display
    light = state.info.fresh("light", mono)
    room = float(light.get("room", 0.0)) if light else 0.0
    if "lux" in light:
        lux, source = float(light["lux"]), "ha"
    else:
        lat, lon = where(settings, state, mono) or DEFAULT_PLACE
        el = sun_elevation(lat, lon, now)
        weather = state.info.fresh("weather", mono)
        factor = WEATHER_FACTOR.get(str(weather.get("condition", "")), 1.0) if weather else 1.0
        lux, source = clear_sky_lux(el) * factor * INDOOR, "sun"
    want = max(curve(lux), room_brightness(room), d.auto_min)
    return Reading(int(round(min(want, d.auto_max))), source, lux)


class AutoBrightness:
    """Works out the brightness the panel should have right now, and pauses on a manual change."""

    def __init__(self, store: SettingsStore, state: AppState, clock=datetime.now, wall=time.time) -> None:
        self.store = store
        self.state = state
        self.clock = clock
        self.wall = wall
        self.reading: Reading | None = None
        self._at = -1e9
        store.on_change(self._on_settings)

    def _on_settings(self, old, new) -> None:
        if not new.display.auto_brightness:
            self.state.auto_paused_until = 0.0
        elif old.display.brightness != new.display.brightness and old.display.auto_brightness:
            self.state.auto_paused_until = self.wall() + PAUSE_S  # set by hand: hold it for an hour
        if (old.display.auto_min, old.display.auto_max, old.system.latitude, old.system.longitude) != (
                new.display.auto_min, new.display.auto_max, new.system.latitude, new.system.longitude):
            self._at = -1e9

    def resume(self) -> None:
        self.state.auto_paused_until = 0.0
        self._at = -1e9

    @property
    def active(self) -> bool:
        return self.store.current.display.auto_brightness and self.wall() >= self.state.auto_paused_until

    def target(self, mono: float) -> int:
        """The brightness to show: the automatic's, or the setting when it is off or paused."""
        s = self.store.current
        if not self.active:
            return s.display.brightness
        if mono - self._at > 5 or self.reading is None:  # cheap, but no need for every frame
            self.reading = compute(s, self.state, self.clock(), mono)
            self._at = mono
        return self.reading.target
