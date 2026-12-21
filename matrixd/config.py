"""Typed, validated settings stored as JSON with atomic saves.

Every value coming from disk or from the web UI goes through ``Settings.from_dict``,
which clamps numbers, checks colours and times and falls back to defaults for
anything missing or malformed. A broken settings file can never stop the panel.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
import threading
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Any

from .fonts import FAMILIES as _FONTS

FONT_FAMILIES = tuple(_FONTS)

HEX_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")
HHMM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
IDLE_MODES = ("off", "clock", "clock_info", "ambient", "pet", "mix")
CLOCK_STYLES = ("digits", "words", "analog", "binary", "scene")
AMBIENT_STYLES = ("lava", "stars", "life", "fire", "aurora", "plasma", "fireworks", "aquarium", "code", "shuffle")
# what "Abwechselnd" (idle mode "mix") can rotate through
MIX_ITEMS = ("info", "digits", "words", "analog", "binary", "scene", "ambient", "pet", "stats", "countdown")
COUNTDOWN_ICONS = ("star", "gift", "plane", "cake", "heart", "tree", "party")
DATE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])$")
_IDLE_RENAMED = {"clock_date": "clock_info"}  # older settings files
HARDWARE_MAPPINGS = ("adafruit-hat-pwm", "adafruit-hat", "regular", "regular-pi1")


def _color(value: Any, default: str) -> str:
    return value.upper() if isinstance(value, str) and HEX_COLOR.match(value) else default


def _time(value: Any, default: str) -> str:
    return value if isinstance(value, str) and HHMM.match(value) else default


def _int(value: Any, default: int, lo: int, hi: int) -> int:
    try:
        return max(lo, min(hi, int(value)))
    except (TypeError, ValueError):
        return default


GAIN_MIN = 40
MAX_PANELS = 24


def _gains(value: Any) -> list:
    """Per-panel [r, g, b] percentages; anything unreadable counts as 100 (no change)."""
    if not isinstance(value, list):
        return []
    out = []
    for g in value[:MAX_PANELS]:
        g = g if isinstance(g, list) and len(g) == 3 else [100, 100, 100]
        out.append([_int(c, 100, GAIN_MIN, 100) for c in g])
    while out and out[-1] == [100, 100, 100]:  # trailing neutral panels need not be stored
        out.pop()
    return out


def _white(value: Any, default: list) -> list:
    """One [r, g, b] white balance in percent (GAIN_MIN..100)."""
    if not isinstance(value, list) or len(value) != 3:
        return list(default)
    return [_int(c, d, GAIN_MIN, 100) for c, d in zip(value, default)]


def _bool(value: Any, default: bool) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        if value.lower() in ("1", "true", "on", "yes"):
            return True
        if value.lower() in ("0", "false", "off", "no"):
            return False
    return default


def _coord(value: Any, limit: float) -> float | None:
    """A latitude (limit 90) or longitude (limit 180) in degrees, or None if unset or invalid."""
    if isinstance(value, bool) or value is None:
        return None
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    return round(v, 3) if -limit <= v <= limit else None


def _choice(value: Any, default: str, options: tuple[str, ...]) -> str:
    return value if value in options else default


@dataclass
class DisplaySettings:
    brightness: int = 70  # 1..100; with auto_brightness the value set by hand, held for an hour
    auto_brightness: bool = False  # follow daylight and room light (see brightness.py)
    auto_min: int = 8  # the automatic stays within auto_min..auto_max
    auto_max: int = 100
    show_progress: bool = True
    progress_color: str = "#1ED760"
    progress_use_accent: bool = False  # use the album's accent colour instead
    font: str = "modern"  # one of fonts.FAMILIES
    lyrics: bool = False  # current line of the song under the cover (synced lyrics from lrclib.net)
    lyrics_offset: int = 0  # ms; positive = text earlier (for speakers with delay, e.g. Bluetooth)
    up_next: bool = False  # the next song fades in during the last seconds of a song
    bed_light: bool = False  # Home Assistant colours the bed light like the cover (sensor "Musikfarbe")
    # Per-panel colour correction, [red, green, blue] in percent (40..100), panels counted
    # left to right, top to bottom. Panels from different batches differ in brightness and
    # tint; the brighter ones are turned down to match. Empty = no correction.
    panel_gains: list = field(default_factory=list)
    # White balance that follows the brightness, [r, g, b] percent: the LEDs drift from a
    # pink white when bright (green falls behind) to a cyan white when dim (red falls behind).
    # white_dim holds at brightness 10 % and below, white_bright at 100 %, blended between.
    white_dim: list = field(default_factory=lambda: [100, 90, 82])
    white_bright: list = field(default_factory=lambda: [78, 100, 80])

    @classmethod
    def from_dict(cls, d: dict) -> "DisplaySettings":
        x = cls()
        return cls(
            brightness=_int(d.get("brightness"), x.brightness, 1, 100),
            auto_brightness=_bool(d.get("auto_brightness"), x.auto_brightness),
            auto_min=_int(d.get("auto_min"), x.auto_min, 1, 100),
            auto_max=max(_int(d.get("auto_min"), x.auto_min, 1, 100), _int(d.get("auto_max"), x.auto_max, 1, 100)),
            show_progress=_bool(d.get("show_progress"), x.show_progress),
            progress_color=_color(d.get("progress_color"), x.progress_color),
            progress_use_accent=_bool(d.get("progress_use_accent"), x.progress_use_accent),
            font=_choice(d.get("font"), x.font, FONT_FAMILIES),
            lyrics=_bool(d.get("lyrics"), x.lyrics),
            lyrics_offset=_int(d.get("lyrics_offset"), x.lyrics_offset, -3000, 3000),
            up_next=_bool(d.get("up_next"), x.up_next),
            bed_light=_bool(d.get("bed_light"), x.bed_light),
            panel_gains=_gains(d.get("panel_gains")),
            white_dim=_white(d.get("white_dim"), x.white_dim),
            white_bright=_white(d.get("white_bright"), x.white_bright),
        )


BRANCH = re.compile(r"^[A-Za-z0-9._/-]{1,100}$")


def _name(v: Any, default: str) -> str:
    """A device name: printable, single spaces, at most 32 characters."""
    if not isinstance(v, str):
        return default
    v = " ".join("".join(ch for ch in v if ch.isprintable()).split())[:32].strip()
    return v or default


def _place(v: Any) -> str:
    """A place name for the web UI: printable, single spaces, at most 80 characters."""
    if not isinstance(v, str):
        return ""
    return " ".join("".join(ch for ch in v if ch.isprintable()).split())[:80].strip()


def _countdowns(value: Any) -> list:
    """Up to 8 dates to count down to: {name, date (YYYY-MM-DD), icon, yearly}."""
    if not isinstance(value, list):
        return []
    out = []
    for c in value[:8]:
        if not isinstance(c, dict) or not isinstance(c.get("date"), str) or not DATE.match(c["date"]):
            continue
        out.append({"name": _name(c.get("name"), "Countdown")[:24], "date": c["date"],
                    "icon": _choice(c.get("icon"), "star", COUNTDOWN_ICONS), "yearly": _bool(c.get("yearly"), False)})
    return out


def _items(value: Any, default: list) -> list:
    if not isinstance(value, list):
        return list(default)
    out = [v for v in dict.fromkeys(value) if v in MIX_ITEMS]
    return out or list(default)


@dataclass
class IdleSettings:
    # off | clock | clock_info (clock with date, weather and room climate) | ambient | pet | mix (rotates)
    mode: str = "clock"
    color: str = "#1ED760"
    clock: str = "digits"  # face of "Uhr": digits | words | analog | binary | scene
    ambient: str = "lava"  # see AMBIENT_STYLES; shuffle = a different one every few minutes
    pet_name: str = "Pixel"
    mix: list = field(default_factory=lambda: ["info", "scene", "ambient", "pet"])
    mix_minutes: int = 5
    countdowns: list = field(default_factory=list)
    countdown_info: bool = True  # the next countdown as a line on "Uhr + Info"
    rain: bool = True  # rain warning on "Uhr + Info" (DWD radar, needs the place)
    # Idle screen is hidden between quiet_start and quiet_end. Equal = disabled.
    quiet_start: str = "00:00"
    quiet_end: str = "00:00"

    @classmethod
    def from_dict(cls, d: dict) -> "IdleSettings":
        x = cls()
        return cls(
            mode=_choice(_IDLE_RENAMED.get(d.get("mode"), d.get("mode")), x.mode, IDLE_MODES),
            color=_color(d.get("color"), x.color),
            clock=_choice(d.get("clock"), x.clock, CLOCK_STYLES),
            ambient=_choice(d.get("ambient"), x.ambient, AMBIENT_STYLES),
            pet_name=_name(d.get("pet_name"), x.pet_name)[:12].strip() or x.pet_name,
            mix=_items(d.get("mix"), x.mix),
            mix_minutes=_int(d.get("mix_minutes"), x.mix_minutes, 1, 60),
            countdowns=_countdowns(d.get("countdowns")),
            countdown_info=_bool(d.get("countdown_info"), x.countdown_info),
            rain=_bool(d.get("rain"), x.rain),
            quiet_start=_time(d.get("quiet_start"), x.quiet_start),
            quiet_end=_time(d.get("quiet_end"), x.quiet_end),
        )


@dataclass
class MatrixSettings:
    """Hardware options. Changes need a restart of the daemon."""

    # Defaults match this panel: four 64x64 panels, two chained on each of two
    # outputs of an "active-3" style board ("Raspberry Pi LED-Matrix Controller").
    rows: int = 64
    cols: int = 64
    chain_length: int = 2
    parallel: int = 2
    hardware_mapping: str = "regular"
    # The bottom panel row is on output 1, so the image halves are swapped.
    parallel_reversed: bool = True
    gpio_slowdown: int = 4  # verified clean on the Pi 4 (2026-12-03)
    pwm_bits: int = 11
    pwm_lsb_nanoseconds: int = 130
    # Time-dither the lowest bit planes: 1 nearly doubles the refresh rate at full colour
    # depth (measured on the Pi 4 with 4x 64x64: 124 Hz -> 219 Hz).
    pwm_dither_bits: int = 1
    limit_refresh_rate_hz: int = 0  # 0 = unlimited
    show_refresh_rate: bool = False
    # Choose GPIO slowdown (and colour depth on slow Pis) to suit the detected Raspberry Pi.
    auto_tune: bool = True

    @property
    def width(self) -> int:
        return self.cols * self.chain_length

    @property
    def height(self) -> int:
        return self.rows * self.parallel

    @classmethod
    def from_dict(cls, d: dict) -> "MatrixSettings":
        x = cls()
        return cls(
            rows=_int(d.get("rows"), x.rows, 8, 128),
            cols=_int(d.get("cols"), x.cols, 8, 128),
            chain_length=_int(d.get("chain_length"), x.chain_length, 1, 8),
            parallel=_int(d.get("parallel"), x.parallel, 1, 3),
            hardware_mapping=_choice(d.get("hardware_mapping"), x.hardware_mapping, HARDWARE_MAPPINGS),
            parallel_reversed=_bool(d.get("parallel_reversed"), x.parallel_reversed),
            gpio_slowdown=_int(d.get("gpio_slowdown"), x.gpio_slowdown, 0, 5),
            pwm_bits=_int(d.get("pwm_bits"), x.pwm_bits, 1, 11),
            pwm_lsb_nanoseconds=_int(d.get("pwm_lsb_nanoseconds"), x.pwm_lsb_nanoseconds, 50, 3000),
            pwm_dither_bits=_int(d.get("pwm_dither_bits"), x.pwm_dither_bits, 0, 2),
            limit_refresh_rate_hz=_int(d.get("limit_refresh_rate_hz"), x.limit_refresh_rate_hz, 0, 1000),
            show_refresh_rate=_bool(d.get("show_refresh_rate"), x.show_refresh_rate),
            auto_tune=_bool(d.get("auto_tune"), x.auto_tune),
        )


@dataclass
class SystemSettings:
    name: str = "Matrix"  # shown in the browser, in Home Assistant and on the panel
    onboarded: bool = False  # the guided first setup has been finished or skipped
    auto_update: bool = True  # install updates from GitHub every night
    update_hour: int = 4  # local hour for the nightly update
    branch: str = "main"  # GitHub branch to follow
    # Where the panel is, for sunrise and sunset in automatic brightness. None = unset.
    latitude: float | None = None
    longitude: float | None = None
    place: str = ""  # the place's name as chosen in the web UI ("" = picked by the browser)

    @classmethod
    def from_dict(cls, d: dict) -> "SystemSettings":
        x = cls()
        branch = d.get("branch")
        return cls(
            name=_name(d.get("name"), x.name),
            onboarded=_bool(d.get("onboarded"), x.onboarded),
            auto_update=_bool(d.get("auto_update"), x.auto_update),
            update_hour=_int(d.get("update_hour"), x.update_hour, 0, 23),
            branch=branch if isinstance(branch, str) and BRANCH.match(branch) and ".." not in branch else x.branch,
            latitude=_coord(d.get("latitude"), 90),
            longitude=_coord(d.get("longitude"), 180),
            place=_place(d.get("place")),
        )


@dataclass
class Settings:
    display: DisplaySettings = field(default_factory=DisplaySettings)
    idle: IdleSettings = field(default_factory=IdleSettings)
    matrix: MatrixSettings = field(default_factory=MatrixSettings)
    system: SystemSettings = field(default_factory=SystemSettings)

    @classmethod
    def from_dict(cls, d: Any) -> "Settings":
        d = d if isinstance(d, dict) else {}

        def section(name: str) -> dict:
            v = d.get(name)
            return v if isinstance(v, dict) else {}

        return cls(
            display=DisplaySettings.from_dict(section("display")),
            idle=IdleSettings.from_dict(section("idle")),
            matrix=MatrixSettings.from_dict(section("matrix")),
            system=SystemSettings.from_dict(section("system")),
        )

    def to_dict(self) -> dict:
        return asdict(self)

    def merged(self, patch: dict) -> "Settings":
        """Return new settings with a (partial, nested) patch applied and validated."""
        base = self.to_dict()
        for name, values in (patch or {}).items():
            if name in base and isinstance(values, dict):
                base[name].update(values)
        return Settings.from_dict(base)


class SettingsStore:
    """Loads and saves settings; thread-safe; atomic writes (temp file + rename)."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self._lock = threading.Lock()
        self._settings = self._load()
        self._listeners: list = []

    def _load(self) -> Settings:
        try:
            return Settings.from_dict(json.loads(self.path.read_text(encoding="utf-8")))
        except FileNotFoundError:
            return Settings()
        except (OSError, ValueError):
            # Corrupt file: keep a copy for inspection and start from defaults.
            try:
                self.path.replace(self.path.with_suffix(".corrupt.json"))
            except OSError:
                pass
            return Settings()

    @property
    def current(self) -> Settings:
        return self._settings

    def on_change(self, callback) -> None:
        self._listeners.append(callback)

    def update(self, patch: dict) -> Settings:
        with self._lock:
            new = self._settings.merged(patch)
            self._write(new)
            old, self._settings = self._settings, new
        for cb in self._listeners:
            cb(old, new)
        return new

    def save(self) -> None:
        with self._lock:
            self._write(self._settings)

    def _write(self, settings: Settings) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".settings-", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(settings.to_dict(), f, indent=2)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, self.path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise


def section_names() -> list[str]:
    return [f.name for f in fields(Settings)]
