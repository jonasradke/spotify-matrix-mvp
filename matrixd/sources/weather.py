"""Weather without Home Assistant, from Open-Meteo (api.open-meteo.com, free, no key).

Home Assistant sends the weather over MQTT (info part "weather") where it runs. A panel
without Home Assistant fetches it here instead, for its place (settings
system.latitude/longitude, or the place Home Assistant sends). As soon as Home Assistant
sends weather, this source steps back and only watches.
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Callable

import httpx

from ..config import SettingsStore
from ..state import AppState
from .rain import where

log = logging.getLogger(__name__)

URL = "https://api.open-meteo.com/v1/forecast"
EVERY_S = 15 * 60.0
RETRY_S = 120.0
HA_FRESH_S = 30 * 60.0  # weather from Home Assistant this recent wins

# WMO weather codes (Open-Meteo) -> Home Assistant condition names, which the screens draw
_CODES = {0: "sunny", 1: "partlycloudy", 2: "partlycloudy", 3: "cloudy", 45: "fog", 48: "fog",
          51: "rainy", 53: "rainy", 55: "rainy", 56: "snowy-rainy", 57: "snowy-rainy",
          61: "rainy", 63: "rainy", 65: "pouring", 66: "snowy-rainy", 67: "snowy-rainy",
          71: "snowy", 73: "snowy", 75: "snowy", 77: "snowy", 80: "rainy", 81: "rainy", 82: "pouring",
          85: "snowy", 86: "snowy", 95: "lightning-rainy", 96: "hail", 99: "hail"}


def condition(code: int, day: bool) -> str:
    c = _CODES.get(int(code), "cloudy")
    return "clear-night" if c == "sunny" and not day else c


def parse(data: dict) -> dict:
    cur = data["current"]
    daily = data.get("daily") or {}
    w = {"temp": float(cur["temperature_2m"]), "condition": condition(cur["weather_code"], bool(cur["is_day"])),
         "night": not bool(cur["is_day"])}
    hi, lo = daily.get("temperature_2m_max") or [], daily.get("temperature_2m_min") or []
    if hi and lo and hi[0] is not None and lo[0] is not None:
        w["high"], w["low"] = float(hi[0]), float(lo[0])
    return w


class WeatherSource:
    def __init__(self, store: SettingsStore, state: AppState, http: httpx.AsyncClient,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self.store = store
        self.state = state
        self.http = http
        self.clock = clock
        self._wrote_at: float | None = None  # when this source last set the weather
        self._stop = asyncio.Event()
        self._wake = asyncio.Event()
        store.on_change(self._on_settings)

    def _on_settings(self, old, new) -> None:
        if (old.system.latitude, old.system.longitude) != (new.system.latitude, new.system.longitude):
            self._wake.set()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()

    def ha_sends(self) -> bool:
        at = self.state.info.at.get("weather")
        return at is not None and at != self._wrote_at and self.clock() - at < HA_FRESH_S

    async def fetch(self) -> float:
        """One update; returns the seconds until the next."""
        if self.ha_sends():
            return EVERY_S
        place = where(self.store.current, self.state, self.clock())
        if place is None:
            return 60.0  # the place may be set in the web UI soon
        try:
            r = await self.http.get(URL, timeout=15, params={
                "latitude": f"{place[0]:.2f}", "longitude": f"{place[1]:.2f}",
                "current": "temperature_2m,weather_code,is_day",
                "daily": "temperature_2m_max,temperature_2m_min", "timezone": "auto", "forecast_days": 1})
            r.raise_for_status()
            weather = parse(r.json())
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as e:
            log.info("weather failed: %s", e)
            return RETRY_S
        if self.ha_sends():  # Home Assistant came in while we waited
            return EVERY_S
        now = self.clock()
        self.state.info.update({"weather": weather}, now)
        self._wrote_at = now
        return EVERY_S

    def wake(self) -> None:
        """Fetch now instead of waiting for the next round."""
        self._wake.set()

    async def run(self) -> None:
        while not self._stop.is_set():
            self._wake.clear()
            try:
                delay = await self.fetch()
            except Exception:  # noqa: BLE001
                log.exception("weather update failed")
                delay = RETRY_S
            try:
                await asyncio.wait_for(self._wake.wait(), timeout=delay)
            except asyncio.TimeoutError:
                pass
