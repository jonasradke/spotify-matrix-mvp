"""Listening stats: how long music played per day, and which songs and artists.

Counted from what the panel sees Spotify play (also while the panel is off). A song counts
as played after 30 seconds. Kept for 62 days in stats.json in the data folder.
"""

from __future__ import annotations

import asyncio
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Callable

from .keep import Keep
from .state import AppState

PLAYED_AFTER_MS = 30_000
KEEP_DAYS = 62
MAX_TRACKS = 300  # per day
SAVE_EVERY_S = 60.0


def main_artist(artist: str) -> str:
    return artist.split(", ")[0].strip() or artist


class ListeningStats:
    def __init__(self, path: Path | None, state: AppState, clock: Callable[[], float] = time.monotonic,
                 today: Callable[[], datetime] = datetime.now) -> None:
        self.keep = Keep(path)
        self.state = state
        self.clock = clock
        self.today = today
        self._last: float | None = None
        self._track = ""
        self._heard = 0  # ms of the current track heard in this run
        self._saved = clock()
        self._stop = asyncio.Event()

    @property
    def days(self) -> dict:
        return self.keep.section("days")

    def _day(self, d: date) -> dict:
        key = d.isoformat()
        day = self.days.get(key)
        if not isinstance(day, dict):
            day = self.days[key] = {"ms": 0, "plays": 0, "t": {}, "a": {}}
            for old in sorted(self.days)[:-KEEP_DAYS]:
                del self.days[old]
        return day

    def tick(self) -> None:
        now = self.clock()
        dt = 0.0 if self._last is None else now - self._last
        self._last = now
        pb = self.state.playback
        if pb is None or not pb.is_playing or not pb.track_id or dt <= 0 or dt > 5:
            return
        ms = int(dt * 1000)
        day = self._day(self.today().date())
        day["ms"] += ms
        if pb.track_id != self._track:
            self._track, self._heard = pb.track_id, 0
        before = self._heard
        self._heard += ms
        tracks = day["t"]
        entry = tracks.get(pb.track_id)
        if entry is None and len(tracks) < MAX_TRACKS:
            entry = tracks[pb.track_id] = [pb.track[:80], pb.artist[:80], 0, 0]
        if entry is not None:
            entry[2] += ms
            if before < PLAYED_AFTER_MS <= self._heard:
                entry[3] += 1
        if before < PLAYED_AFTER_MS <= self._heard:
            day["plays"] += 1
        artist = main_artist(pb.artist)[:80]
        if artist:
            day["a"][artist] = day["a"].get(artist, 0) + ms
        if now - self._saved > SAVE_EVERY_S:
            self.save()

    def save(self) -> None:
        self._saved = self.clock()
        self.keep.save()

    def summary(self, on: date | None = None) -> dict:
        """Today (minutes, plays, top artist and song) and the last 7 days."""
        on = on or self.today().date()
        today = self.days.get(on.isoformat()) or {"ms": 0, "plays": 0, "t": {}, "a": {}}
        week = []
        artists: dict[str, int] = {}
        for i in range(6, -1, -1):
            d = on - timedelta(days=i)
            day = self.days.get(d.isoformat()) or {}
            week.append({"date": d.isoformat(), "minutes": int(day.get("ms", 0) // 60000)})
            for a, ms in (day.get("a") or {}).items():
                artists[a] = artists.get(a, 0) + ms
        top_track = max(today["t"].values(), key=lambda e: (e[3], e[2]), default=None)
        top_artist = max(today["a"].items(), key=lambda a: a[1], default=None)
        return {
            "minutes": int(today["ms"] // 60000),
            "plays": int(today["plays"]),
            "top_artist": top_artist[0] if top_artist else None,
            "top_track": {"track": top_track[0], "artist": top_track[1], "plays": top_track[3]} if top_track else None,
            "week": week,
            "week_minutes": sum(d["minutes"] for d in week),
            "week_artists": [a for a, _ in sorted(artists.items(), key=lambda a: -a[1])[:5]],
        }

    def stop(self) -> None:
        self._stop.set()

    async def run(self) -> None:
        while not self._stop.is_set():
            self.tick()
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=1.0)
            except asyncio.TimeoutError:
                pass
        self.save()


def duration_text(minutes: int) -> str:
    return f"{minutes} min" if minutes < 60 else f"{minutes // 60}:{minutes % 60:02d} h"
