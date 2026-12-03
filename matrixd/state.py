"""Runtime state shared between sources (Spotify, HA, web) and the display.

Everything runs on one asyncio loop, so plain attribute access is safe. The
compositor only reads; sources and the web API write.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional


@dataclass
class Message:
    text: str
    color: str = "#FFFFFF"
    until: float = 0.0  # monotonic deadline


@dataclass
class Playback:
    """Filled by the Spotify source in phase 2."""

    track: str = ""
    artist: str = ""
    is_playing: bool = False


@dataclass
class AppState:
    playback: Optional[Playback] = None
    message: Optional[Message] = None
    force_mode: Optional[str] = None  # e.g. HA select; None = automatic
    extras: dict = field(default_factory=dict)
