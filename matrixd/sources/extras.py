"""Extras while music plays: synced lyrics (lrclib.net) and the next song (Spotify queue).

Both are only fetched when their setting is on, once per track (the queue again shortly
before the end, in case it changed). Results land in ``state.lyrics`` / ``state.up_next``.
"""

from __future__ import annotations

import asyncio
import logging
import re
import time
from collections import OrderedDict
from io import BytesIO
from typing import Callable

import httpx
from PIL import Image

from ..config import SettingsStore
from ..state import AppState, Lyrics, Playback, UpNext

log = logging.getLogger(__name__)

LRCLIB = "https://lrclib.net/api"
QUEUE_RECHECK_S = 25.0  # fetch the queue again this long before the end of a song
_STAMP = re.compile(r"\[(\d+):(\d+(?:\.\d+)?)\]")


def parse_lrc(text: str) -> list[tuple[int, str]]:
    """``[mm:ss.xx] line`` (several stamps per line allowed) -> sorted (ms, line)."""
    out = []
    for raw in (text or "").splitlines():
        stamps = _STAMP.findall(raw)
        line = _STAMP.sub("", raw).strip()
        for m, s in stamps:
            out.append((int(m) * 60000 + int(float(s) * 1000), line))
    return sorted(out)


def first_artist(artist: str) -> str:
    return artist.split(",")[0].strip()


class MusicExtras:
    def __init__(self, store: SettingsStore, state: AppState, http: httpx.AsyncClient, spotify=None,
                 clock: Callable[[], float] = time.monotonic, thumb: int = 26) -> None:
        self.store = store
        self.state = state
        self.http = http
        self.spotify = spotify
        self.clock = clock
        self.thumb = thumb  # size of the next song's cover in panel pixels
        self._lyrics_cache: OrderedDict[str, list] = OrderedDict()
        self._lyrics_for = ""
        self._queue_for: tuple[str, bool] = ("", False)
        self._stop = asyncio.Event()

    def stop(self) -> None:
        self._stop.set()

    async def lyrics(self, pb: Playback) -> list[tuple[int, str]]:
        if pb.track_id in self._lyrics_cache:
            return self._lyrics_cache[pb.track_id]
        params = {"track_name": pb.track, "artist_name": first_artist(pb.artist), "album_name": pb.album,
                  "duration": round(pb.duration_ms / 1000)}
        lines: list = []
        try:
            r = await self.http.get(f"{LRCLIB}/get", params=params, timeout=10)
            data = r.json() if r.status_code == 200 else None
            if not (data and data.get("syncedLyrics")):  # not found exactly: search, closest length wins
                r = await self.http.get(f"{LRCLIB}/search", timeout=10,
                                        params={"track_name": pb.track, "artist_name": first_artist(pb.artist)})
                hits = [h for h in (r.json() if r.status_code == 200 else []) if h.get("syncedLyrics")]
                hits.sort(key=lambda h: abs((h.get("duration") or 0) - pb.duration_ms / 1000))
                data = hits[0] if hits and abs((hits[0].get("duration") or 0) - pb.duration_ms / 1000) < 4 else None
            lines = parse_lrc(data["syncedLyrics"]) if data else []
        except (httpx.HTTPError, ValueError) as e:
            log.info("lyrics failed: %s", e)
            return []  # not cached: try again next track change
        self._lyrics_cache[pb.track_id] = lines
        while len(self._lyrics_cache) > 100:
            self._lyrics_cache.popitem(last=False)
        return lines

    async def next_song(self, after: str) -> UpNext | None:
        if self.spotify is None or not self.spotify.linked:
            return None
        try:
            data = await self.spotify.queue()
        except (httpx.HTTPError, Exception) as e:  # noqa: BLE001 - never stop the loop
            log.info("queue failed: %s", e)
            return None
        items = (data or {}).get("queue") or []
        if not items:
            return UpNext(after=after)
        item = items[0]
        if item.get("type") == "episode":
            images = item.get("images") or (item.get("show") or {}).get("images") or []
            artist = (item.get("show") or {}).get("name", "")
        else:
            images = (item.get("album") or {}).get("images") or []
            artist = ", ".join(a.get("name", "") for a in item.get("artists") or [])
        art = None
        small = sorted(images, key=lambda i: i.get("width") or 0)
        url = next((i["url"] for i in small if (i.get("width") or 0) >= 64), small[-1]["url"] if small else "")
        if url:
            try:
                r = await self.http.get(url, timeout=10)
                r.raise_for_status()
                art = Image.open(BytesIO(r.content)).convert("RGB").resize((self.thumb, self.thumb),
                                                                           Image.Resampling.LANCZOS)
            except Exception as e:  # noqa: BLE001
                log.info("next cover failed: %s", e)
        return UpNext(after=after, track=item.get("name", ""), artist=artist, art=art)

    async def tick(self) -> None:
        pb = self.state.playback
        d = self.store.current.display
        if pb is None or not pb.track_id:
            return
        if d.lyrics and self._lyrics_for != pb.track_id:
            self._lyrics_for = pb.track_id
            self.state.lyrics = Lyrics(pb.track_id, [])
            lines = await self.lyrics(pb)
            if self.state.playback is not None and self.state.playback.track_id == pb.track_id:
                self.state.lyrics = Lyrics(pb.track_id, lines)
        if d.up_next and pb.is_playing:
            near_end = bool(pb.duration_ms) and pb.duration_ms - pb.progress_at(self.clock()) < QUEUE_RECHECK_S * 1000
            if self._queue_for != (pb.track_id, near_end) and (self._queue_for[0] != pb.track_id or near_end):
                self._queue_for = (pb.track_id, near_end)
                nxt = await self.next_song(pb.track_id)
                if nxt is not None:
                    self.state.up_next = nxt

    async def run(self) -> None:
        while not self._stop.is_set():
            try:
                await self.tick()
            except Exception:  # noqa: BLE001
                log.exception("music extras failed")
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=1.0)
            except asyncio.TimeoutError:
                pass
