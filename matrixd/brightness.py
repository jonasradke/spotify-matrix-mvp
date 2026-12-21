"""Automatic brightness: bright by day, dim in a dark room, never blinding at night.

Inputs, best first:
  1. Home Assistant (MQTT ``info/set`` part "light"): ``lux`` = the light sensor in the room
     (if it fails: outdoor light times how far the blinds are open) and ``room`` = how bright
     the room lights are, 0..1.
  2. Without Home Assistant: the sun's height for the time and place (settings
     system.latitude/longitude, else the place Home Assistant sends, else central Germany), dimmed by the weather condition when
     Home Assistant sends one.
The brighter of daylight and room light wins, between display.auto_min and auto_max.
Changing the brightness by hand pauses the automatic for an hour, and the automatic learns from
it (``Learned``): the next time the light is like this, it picks about what was chosen. Light
levels are learned in steps of half a decade of lux; in the dark without a light sensor (sun
only) it learns by the hour instead, since an evening with the lights on and the middle of the
night look the same to the sun.
"""

from __future__ import annotations

import math
import time
import json
import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from .config import SettingsStore
from .sources.rain import where
from .state import AppState

log = logging.getLogger(__name__)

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
LEARN_RATE = 0.6  # how far one manual change moves what was learned toward it
LEARN_SETTLE_S = 20.0  # a slider drag is learned once it has rested this long
LEARN_MAX = 60.0  # learned offsets stay within this many percentage points
DARK_LUX = 1.0  # below this (indoor lux, sun only) the hour of day is what counts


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
    base: float = 0.0  # the target before what was learned
    hour: int = 0  # local hour it was computed for


class Learned:
    """Offsets (percentage points) learned from manual changes, by light level or by hour."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path
        self.offsets: dict[str, float] = {}
        if path is not None:
            try:
                data = json.loads(Path(path).read_text(encoding="utf-8"))
                self.offsets = {str(k): float(v) for k, v in data.get("offsets", {}).items()}
            except (OSError, ValueError, TypeError, AttributeError):
                pass

    @staticmethod
    def _lux_keys(source: str, lux: float) -> list[tuple[str, float]]:
        """The two neighbouring light-level steps and their weights."""
        x = math.log10(max(0.0, lux) + 1) * 2  # steps of half a decade
        lo = math.floor(x)
        w = x - lo
        return [(f"{source}:{lo}", 1 - w), (f"{source}:{lo + 1}", w)]

    def keys(self, r: Reading) -> list[tuple[str, float]]:
        if r.source == "sun" and r.lux < DARK_LUX:
            return [(f"hour:{r.hour}", 1.0)]
        return self._lux_keys(r.source, r.lux)

    def offset(self, r: Reading) -> float:
        known = [(self.offsets[k], w) for k, w in self.keys(r) if k in self.offsets and w > 0]
        if not known:
            if r.source == "sun" and r.lux < DARK_LUX:  # an hour without data: borrow from its neighbours
                near = [self.offsets[f"hour:{(r.hour + d) % 24}"] for d in (-1, 1)
                        if f"hour:{(r.hour + d) % 24}" in self.offsets]
                return sum(near) / len(near) / 2 if near else 0.0
            return 0.0
        total = sum(w for _, w in known)
        return sum(v * w for v, w in known) / total

    def learn(self, r: Reading, chosen: int) -> None:
        want = chosen - r.base
        for k, w in self.keys(r):
            if w <= 0:
                continue
            old = self.offsets.get(k, 0.0)
            self.offsets[k] = max(-LEARN_MAX, min(LEARN_MAX, old + LEARN_RATE * w * (want - old)))
        self.save()

    def forget(self) -> None:
        self.offsets = {}
        self.save()

    def save(self) -> None:
        if self.path is None:
            return
        try:
            tmp = Path(self.path).with_suffix(".tmp")
            tmp.write_text(json.dumps({"offsets": {k: round(v, 2) for k, v in self.offsets.items()}}),
                           encoding="utf-8")
            tmp.replace(self.path)
        except OSError as e:
            log.warning("cannot save learned brightness: %s", e)


def compute(settings, state: AppState, now: datetime, mono: float, learned: Learned | None = None) -> Reading:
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
    base = max(curve(lux), room_brightness(room))
    r = Reading(0, source, lux, base, now.astimezone().hour if now.tzinfo else now.hour)
    want = base + (learned.offset(r) if learned is not None else 0.0)
    r.target = int(round(min(max(want, d.auto_min), d.auto_max)))
    return r


class AutoBrightness:
    """Works out the brightness the panel should have right now, and pauses on a manual change."""

    def __init__(self, store: SettingsStore, state: AppState, clock=datetime.now, wall=time.time,
                 learned: Learned | None = None) -> None:
        self.store = store
        self.state = state
        self.clock = clock
        self.wall = wall
        self.learned = learned or Learned()
        self.reading: Reading | None = None
        self._at = -1e9
        self._pending: tuple[Reading, float] | None = None  # the reading a manual change answers, since when
        store.on_change(self._on_settings)

    def _on_settings(self, old, new) -> None:
        if not new.display.auto_brightness:
            self.state.auto_paused_until = 0.0
            self._pending = None
        elif old.display.brightness != new.display.brightness and old.display.auto_brightness:
            # set by hand: hold it for an hour, and learn from it once the slider has come to rest
            if self.wall() >= self.state.auto_paused_until and self.reading is not None:
                self._pending = (self.reading, self.wall())  # what the automatic showed when it was overruled
            elif self._pending is not None:
                self._pending = (self._pending[0], self.wall())
            self.state.auto_paused_until = self.wall() + PAUSE_S
        if (old.display.auto_min, old.display.auto_max, old.system.latitude, old.system.longitude) != (
                new.display.auto_min, new.display.auto_max, new.system.latitude, new.system.longitude):
            self._at = -1e9

    def resume(self) -> None:
        self._commit()
        self.state.auto_paused_until = 0.0
        self._at = -1e9

    def forget(self) -> None:
        """Drop everything learned from manual changes."""
        self._pending = None
        self.learned.forget()
        self._at = -1e9

    def _commit(self, force: bool = True) -> None:
        if self._pending is None:
            return
        reading, at = self._pending
        if not force and self.wall() - at < LEARN_SETTLE_S:
            return
        self._pending = None
        self.learned.learn(reading, self.store.current.display.brightness)
        log.info("learned brightness %s %% at %.1f lx (%s, %d h)", self.store.current.display.brightness,
                 reading.lux, reading.source, reading.hour)

    @property
    def active(self) -> bool:
        return self.store.current.display.auto_brightness and self.wall() >= self.state.auto_paused_until

    def target(self, mono: float) -> int:
        """The brightness to show: the automatic's, or the setting when it is off or paused."""
        s = self.store.current
        self._commit(force=False)
        if not self.active:
            return s.display.brightness
        if mono - self._at > 5 or self.reading is None:  # cheap, but no need for every frame
            self.reading = compute(s, self.state, self.clock(), mono, self.learned)
            self._at = mono
        return self.reading.target
