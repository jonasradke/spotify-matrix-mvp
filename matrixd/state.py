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
class AppState:
    playback: Optional[Playback] = None
    force_mode: Optional[str] = None  # e.g. HA select; None = automatic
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
