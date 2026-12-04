"""Which Raspberry Pi this is, and panel timing that suits it.

Only the values that depend on the Pi are tuned here: how much to slow down the GPIO
(faster Pis drive the panel faster than it can follow) and the colour depth on boards
with one CPU core. How the panels are wired (size, chains, board) cannot be measured
and stays as set in the web UI.
"""

from __future__ import annotations

import dataclasses
from pathlib import Path

from ..config import MatrixSettings

MODEL_FILE = Path("/proc/device-tree/model")


def pi_model(path: Path = MODEL_FILE) -> str | None:
    """'Raspberry Pi 4 Model B Rev 1.5', or None when this is not a Pi (e.g. the PC)."""
    try:
        text = path.read_bytes().rstrip(b"\x00").decode("ascii", "replace").strip()
    except OSError:
        return None
    return text or None


def family(model: str | None) -> str | None:
    """Short name: pi1, zero, pi2, pi3, zero2, pi4, pi5 – or None if unknown."""
    if not model or "Raspberry Pi" not in model:
        return None
    m = model.replace("Raspberry Pi", "").strip()
    if m.startswith("Zero 2"):
        return "zero2"
    if m.startswith("Zero"):
        return "zero"
    if m.startswith(("5", "Compute Module 5", "500")):
        return "pi5"
    if m.startswith(("4", "Compute Module 4", "400")):
        return "pi4"
    if m.startswith(("3", "Compute Module 3")):
        return "pi3"
    if m.startswith("2"):
        return "pi2"
    if m.startswith(("Model", "Compute Module", "1")):
        return "pi1"
    return None


# Recommended --led-slowdown-gpio per Pi, on the safe side: too little shows
# glitches, a bit too much only lowers the refresh rate slightly.
SLOWDOWN = {"pi1": 1, "zero": 1, "pi2": 2, "pi3": 3, "zero2": 3, "pi4": 4}
SINGLE_CORE = {"pi1", "zero"}

NAMES = {
    "pi1": "Raspberry Pi 1",
    "zero": "Raspberry Pi Zero",
    "pi2": "Raspberry Pi 2",
    "pi3": "Raspberry Pi 3",
    "zero2": "Raspberry Pi Zero 2 W",
    "pi4": "Raspberry Pi 4",
    "pi5": "Raspberry Pi 5",
}

PI5_UNSUPPORTED = ("Der Raspberry Pi 5 wird von der Panel-Bibliothek noch nicht unterstützt. "
                   "Bitte einen Raspberry Pi 4, 3 oder Zero 2 W verwenden.")


def tuned(cfg: MatrixSettings, model: str | None) -> tuple[MatrixSettings, dict]:
    """Settings to start the panel with, and the values chosen automatically (for the web UI)."""
    fam = family(model)
    if not cfg.auto_tune or fam is None or fam not in SLOWDOWN:
        return cfg, {}
    changes: dict = {"gpio_slowdown": SLOWDOWN[fam]}
    if fam in SINGLE_CORE and cfg.width * cfg.height > 64 * 64:
        # one core cannot refresh many pixels at full colour depth without flicker
        changes["pwm_bits"] = min(cfg.pwm_bits, 8)
    return dataclasses.replace(cfg, **changes), changes
