"""Runtime state shared between sources (Spotify, HA, web) and the display.

Everything runs on one asyncio loop, so plain attribute access is safe. The
compositor only reads; sources and the web API write.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass
class Playback:
    """What Spotify is playing. Progress is interpolated between polls."""

    track_id: str = ""
    track: str = ""
    artist: str = ""
    album: str = ""
    art_url: str = ""  # small image for the panel
    art_url_large: str = ""  # for the web UI
    art: Any = None  # PIL image (64x64) once downloaded
    accent: Optional[tuple[int, int, int]] = None
    duration_ms: int = 0
    progress_ms: int = 0
    fetched_at: float = 0.0  # monotonic time of progress_ms
    is_playing: bool = False
    last_playing: float = 0.0  # monotonic time it was last seen playing

    def progress_at(self, t: float) -> int:
        p = self.progress_ms
        if self.is_playing:
            p += int((t - self.fetched_at) * 1000)
        return max(0, min(self.duration_ms, p)) if self.duration_ms else max(0, p)


@dataclass
class Lyrics:
    """Synced lyrics of one track: (start ms, line) sorted by time; empty = none found."""

    track_id: str = ""
    lines: list = field(default_factory=list)

    def line_at(self, ms: int) -> tuple[int, str]:
        """Index and text of the line sung at ``ms`` (-1, "" before the first)."""
        idx = -1
        for i, (start, _) in enumerate(self.lines):
            if start > ms:
                break
            idx = i
        return (idx, self.lines[idx][1]) if idx >= 0 else (-1, "")


@dataclass
class UpNext:
    """The next song in the Spotify queue, while ``after`` (a track id) plays."""

    after: str = ""
    track: str = ""
    artist: str = ""
    art: Any = None  # small PIL image


INFO_MAX_AGE = {"weather": 3 * 3600.0, "room": 30 * 60.0, "light": 30 * 60.0,
                "place": 30 * 86400.0}  # older data is not shown


@dataclass
class Info:
    """Weather outside and the room climate, sent by Home Assistant (MQTT ``info/set``).

    weather: temp, condition (HA condition name), high, low, night (sun below the horizon)
    room:    temp, humidity, co2
    light:   lux (daylight reaching the room), room (room lights 0..1), for automatic brightness
    place:   lat, lon of the home (sunrise for the automatic brightness, rain radar)
    Each part keeps the monotonic time it arrived; stale parts are not shown.
    """

    weather: dict = field(default_factory=dict)
    room: dict = field(default_factory=dict)
    light: dict = field(default_factory=dict)
    place: dict = field(default_factory=dict)
    at: dict = field(default_factory=dict)  # part -> monotonic time received

    def update(self, data: dict, now: float) -> bool:
        changed = False
        for part in ("weather", "room", "light", "place"):
            if part not in data:
                continue
            value = data[part]
            clean = _clean_info(part, value) if isinstance(value, dict) else {}
            setattr(self, part, clean)
            self.at[part] = now
            changed = True
        return changed

    def fresh(self, part: str, now: float) -> dict:
        """The part if it is recent and not empty, else {}."""
        data = getattr(self, part)
        if not data or now - self.at.get(part, -1e18) > INFO_MAX_AGE[part]:
            return {}
        return data


_INFO_FIELDS = {"weather": {"temp": float, "condition": str, "high": float, "low": float, "night": bool},
                "room": {"temp": float, "humidity": float, "co2": float},
                "light": {"lux": float, "room": float},
                "place": {"lat": float, "lon": float}}


def _clean_info(part: str, value: dict) -> dict:
    out = {}
    for key, kind in _INFO_FIELDS[part].items():
        v = value.get(key)
        if v is None or v == "":
            continue
        try:
            if kind is bool:
                v = v is True or str(v).lower() in ("1", "true", "on", "yes")
            elif kind is float:
                v = float(v)
                if v != v or abs(v) > 1_000_000:  # NaN or nonsense
                    continue
            else:
                v = str(v)[:40]
        except (TypeError, ValueError):
            continue
        out[key] = v
    return out


@dataclass
class AppState:
    playback: Optional[Playback] = None
    switched_off: bool = False  # the panel is switched off (web UI, Home Assistant light); not kept over a restart
    info: Info = field(default_factory=Info)  # weather and room climate from Home Assistant
    lyrics: Optional[Lyrics] = None
    up_next: Optional[UpNext] = None
    rain: Any = None  # sources.rain.Rain: radar forecast for the next two hours
    auto_paused_until: float = 0.0  # wall time; automatic brightness waits after a change by hand
    spotify_status: str = "unlinked"  # unconfigured | unlinked | ok | error | relink
    pairing_code: Optional[str] = None  # set while no web password exists: shown on the panel
    updating: bool = False  # an update is being installed
    test_until: float = 0.0  # monotonic: show the test pattern until then
    calibrate_until: float = 0.0  # monotonic: show the even calibration field until then
    calibrate_level: int = 160  # grey level of the calibration field
    calibrate_panel: int = -1  # the panel being adjusted (numbered on the field), -1 = none
    hello_from: float = 0.0  # monotonic: the startup screen began
    hello_until: float = 0.0  # monotonic: show the startup screen until then
    web_host: str = "matrix.local"  # address shown on the startup screen
    pi_model: Optional[str] = None  # e.g. "Raspberry Pi 4"; None on a PC
    tuning: dict = field(default_factory=dict)  # panel values chosen for this Pi
    refresh_info: dict = field(default_factory=dict)  # measured refresh rates (display/refresh.py)
    display_error: Optional[str] = None  # the LED panel is not running; web UI and preview still are
    extras: dict = field(default_factory=dict)
    pet: Any = None  # pet.Pet
    stats: Any = None  # stats.ListeningStats
    game: Any = None  # games.Arcade
    toast: Any = None  # screens.toast.Toast: a short notice over the screen (Home Assistant)
