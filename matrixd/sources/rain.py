"""Rain warning from the DWD rain radar (via Bright Sky, api.brightsky.dev).

The radar composite "RV" is a nowcast in 5-minute steps for the next two hours on a
1 km grid, updated every 5 minutes; we read the one cell the panel is in. That is as
precise as rain forecasts get (Germany only). Needs the place: settings
system.latitude/longitude, or the place Home Assistant sends (info part "place").
"""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Callable

import httpx

from ..config import SettingsStore
from ..state import AppState

log = logging.getLogger(__name__)

URL = "https://api.brightsky.dev/radar"
STEP = timedelta(minutes=5)
WET_MMH = 0.2  # rain from this rate (mm/h); radar noise and mist stay below
HEAVY_MMH = 4.0  # "Starkregen" from here
MAX_AGE_S = 20 * 60.0  # older forecasts are not shown
EVERY_S = 300.0
RETRY_S = 120.0


def where(settings, state: AppState, mono: float) -> tuple[float, float] | None:
    """The panel's place: set in the web UI, else from Home Assistant, else unknown."""
    s = settings.system
    if s.latitude is not None and s.longitude is not None:
        return s.latitude, s.longitude
    p = state.info.fresh("place", mono)
    if "lat" in p and "lon" in p:
        return p["lat"], p["lon"]
    return None


@dataclass
class Rain:
    """Rain rate (mm/h) per 5-minute slot, by slot start time (UTC)."""

    slots: list[tuple[datetime, float]] = field(default_factory=list)
    at: float = 0.0  # monotonic time fetched

    def summary(self, now: datetime) -> dict | None:
        """{"now": raining now, "start": when it starts (None if now), "end": when it stops
        (None if not within the forecast), "heavy": bool, "snow": False}; None = dry for 2 h."""
        now = now.astimezone(timezone.utc)
        ahead = [(t, v) for t, v in self.slots if t + STEP > now]
        wet = [i for i, (_, v) in enumerate(ahead) if v >= WET_MMH]
        if not wet:
            return None
        first = wet[0]
        raining = ahead[first][0] <= now
        end = None
        for i in range(first + 1, len(ahead)):
            # dry for two slots in a row = it stops (one dry slot is just a gap in the shower)
            if ahead[i][1] < WET_MMH and (i + 1 >= len(ahead) or ahead[i + 1][1] < WET_MMH):
                end = ahead[i][0]
                break
        spell = ahead[first:] if end is None else [x for x in ahead[first:] if x[0] < end]
        return {"now": raining, "start": None if raining else ahead[first][0], "end": end,
                "heavy": max(v for _, v in spell) >= HEAVY_MMH}


def describe(rain: Rain | None, now: datetime, mono: float) -> str | None:
    """One sentence for the web UI, or None without a (recent) forecast."""
    if rain is None or mono - rain.at > MAX_AGE_S:
        return None
    r = rain.summary(now)
    if r is None:
        return "Kein Regen in den nächsten 2 Stunden"
    local = now.astimezone().tzinfo
    what = "Starkregen" if r["heavy"] else "Regen"
    until = f" bis {r['end'].astimezone(local):%H:%M}" if r["end"] else ""
    if r["now"]:
        return f"{what} jetzt{until}"
    return f"{what} ab {r['start'].astimezone(local):%H:%M}{until}"


def parse(data: dict) -> list[tuple[datetime, float]]:
    out = []
    pos = data.get("latlon_position") or {"x": 0, "y": 0}
    for rec in data.get("radar") or []:
        grid = rec.get("precipitation_5")
        if not grid:
            continue
        y = min(len(grid) - 1, max(0, round(pos.get("y", 0))))
        x = min(len(grid[y]) - 1, max(0, round(pos.get("x", 0))))
        t = datetime.fromisoformat(rec["timestamp"])
        out.append((t, grid[y][x] * 0.01 * 12))  # 0.01 mm per 5 min -> mm/h
    return sorted(out)


class RainSource:
    def __init__(self, store: SettingsStore, state: AppState, http: httpx.AsyncClient,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self.store = store
        self.state = state
        self.http = http
        self.clock = clock
        self._stop = asyncio.Event()
        self._wake = asyncio.Event()
        store.on_change(self._on_settings)

    def _on_settings(self, old, new) -> None:
        if (old.idle.rain, old.idle.mode, old.idle.clock, old.system.latitude, old.system.longitude) != (
                new.idle.rain, new.idle.mode, new.idle.clock, new.system.latitude, new.system.longitude):
            self._wake.set()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()

    def wanted(self) -> bool:
        s = self.store.current
        # the info screen shows it; the pet and the landscape react to it
        return s.idle.rain and (s.idle.mode in ("clock_info", "pet", "mix") or
                                (s.idle.mode == "clock" and s.idle.clock == "scene"))

    async def fetch(self) -> float:
        """One update; returns the seconds until the next."""
        if not self.wanted():
            self.state.rain = None
            return 600.0
        place = where(self.store.current, self.state, self.clock())
        if place is None:
            self.state.rain = None
            return 60.0  # Home Assistant may send the place soon
        since = (datetime.now(timezone.utc) - STEP).strftime("%Y-%m-%dT%H:%M:00Z")
        try:
            r = await self.http.get(URL, timeout=15, params={
                "lat": f"{place[0]:.3f}", "lon": f"{place[1]:.3f}", "distance": 0, "format": "plain",
                "date": since})
            r.raise_for_status()
            slots = parse(r.json())
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as e:
            log.info("rain radar failed: %s", e)
            if self.state.rain is not None and self.clock() - self.state.rain.at > MAX_AGE_S:
                self.state.rain = None
            return RETRY_S
        self.state.rain = Rain(slots, self.clock())
        # new radar every 5 minutes, about 6 minutes late: ask shortly after it is out
        return EVERY_S - (time.time() % EVERY_S) + 90

    def wake(self) -> None:
        """Fetch now instead of waiting for the next round."""
        self._wake.set()

    async def run(self) -> None:
        while not self._stop.is_set():
            self._wake.clear()
            try:
                delay = await self.fetch()
            except Exception:  # noqa: BLE001
                log.exception("rain update failed")
                delay = RETRY_S
            try:
                await asyncio.wait_for(self._wake.wait(), timeout=delay)
            except asyncio.TimeoutError:
                pass
