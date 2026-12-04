"""Start the LED panel without ever taking the web UI down with it.

The panel library can fail in two ways: a Python error (missing library, settings
it rejects) or a hard crash inside its C code (segfault, exit()). The first is
caught here. For the second, a marker file is written before the panel starts and
removed once it runs; if a start finds the marker of an earlier start with the same
settings on the same boot, that start crashed, and this one skips the panel. The
web UI and the live preview then run on their own, so the settings can be fixed.

The panel is tried again when the settings change, after a reboot, or on request
(``clear_failure``).
"""

from __future__ import annotations

import dataclasses
import json
import logging
import os
from pathlib import Path

from ..config import MatrixSettings

log = logging.getLogger(__name__)

MARKER = "display-starting.json"

CRASHED = ("Die Matrix ist mit diesen Panel-Einstellungen beim Start abgestürzt. "
           "Prüfe die Einstellungen unter Einrichtung → Panel.")
NO_LIBRARY = "Der Treiber für die LED-Matrix ist nicht installiert."


def _boot_id() -> str:
    try:
        return Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    except OSError:
        return ""


def clear_failure(data_dir: Path) -> None:
    try:
        (Path(data_dir) / MARKER).unlink()
    except FileNotFoundError:
        pass


def drop_privileges(user: str | None) -> None:
    """What the panel library does after starting, for when it did not start."""
    if not user or not hasattr(os, "geteuid") or os.geteuid() != 0:
        return
    import pwd

    try:
        u = pwd.getpwnam(user)
    except KeyError:
        log.warning("user %s not found; staying root", user)
        return
    os.initgroups(user, u.pw_gid)
    os.setgid(u.pw_gid)
    os.setuid(u.pw_uid)
    log.info("running as %s", user)


def start_hardware(cfg: MatrixSettings, user: str | None, data_dir: Path):
    """Returns (driver, None), or (None, a message for the web UI)."""
    marker = Path(data_dir) / MARKER
    attempt = {"settings": dataclasses.asdict(cfg), "boot": _boot_id()}
    try:
        previous = json.loads(marker.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        previous = None
    if previous == attempt:
        log.error("the panel crashed on the last start with these settings; web UI only")
        drop_privileges(user)
        return None, CRASHED

    try:
        marker.write_text(json.dumps(attempt), encoding="utf-8")
    except OSError as e:  # cannot guard the start: still try it
        log.warning("cannot write %s: %s", marker, e)
    try:
        from .driver import HardwareDriver

        driver = HardwareDriver(cfg, user)
    except ImportError as e:
        log.error("panel library missing: %s", e)
        error = NO_LIBRARY
    except Exception as e:
        log.exception("panel failed to start")
        error = f"Die Matrix konnte nicht gestartet werden: {e}"
    else:
        clear_failure(data_dir)
        return driver, None
    clear_failure(data_dir)  # a clean failure: no crash to remember
    drop_privileges(user)
    return None, error
