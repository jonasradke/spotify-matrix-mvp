"""Find the refresh rate the panel holds reliably, and cap it just below that.

Without a cap the panel refreshes as fast as it can, and that speed wobbles (here
198-240 Hz) with what else the Pi is doing. A cap a little under the lowest rate
measured keeps every refresh the same length, so the brightness never flickers with it.

The measurement runs once per panel setup, in a child process (the panel library
cannot be opened twice in one process) before the real panel starts: about four
seconds with show_refresh_rate on, while frames are pushed as in normal use. The
result is kept in refresh.json and used again until the panel settings, the Pi or the
library change.
"""

from __future__ import annotations

import dataclasses
import json
import logging
import re
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from ..config import MatrixSettings

log = logging.getLogger(__name__)

CACHE = "refresh.json"
MEASURE_SECONDS = 4.0
HEADROOM = 0.95  # cap at 95 % of the lowest rate measured
MIN_LIMIT = 60  # below this the measurement is not trusted (flicker is visible anyway)
_HZ = re.compile(r"(?<!lowest: )(?<![\d.])(\d+(?:\.\d+)?)Hz")


def _library_version() -> str:
    try:
        from importlib.metadata import version

        return version("rgbmatrix")
    except Exception:
        return "?"


def cache_key(cfg: MatrixSettings, model: str | None) -> dict:
    timing = dataclasses.asdict(cfg)
    for k in ("limit_refresh_rate_hz", "show_refresh_rate", "auto_tune"):
        timing.pop(k, None)
    return {"matrix": timing, "pi": model or "", "library": _library_version()}


def parse(output: str) -> list[float]:
    """Refresh rates the library printed, one per refresh (lowest-so-far values left out)."""
    return [float(v) for v in _HZ.findall(output)]


def limit_for(samples: list[float]) -> tuple[int, dict]:
    """The cap for these samples (0 = none), and a summary for the log and the web UI."""
    steady = samples[len(samples) // 5:]  # the first refreshes run while the process starts up
    if len(steady) < 50:
        return 0, {"error": "zu wenige Messwerte"}
    low, median = min(steady), statistics.median(steady)
    limit = int(low * HEADROOM)
    info = {"lowest_hz": round(low, 1), "median_hz": round(median, 1)}
    if limit < MIN_LIMIT:
        return 0, {**info, "error": "Bildrate zu niedrig zum Begrenzen"}
    return limit, info


def measure(cfg: MatrixSettings, seconds: float = MEASURE_SECONDS) -> list[float]:
    """Run the panel in a child process and collect the refresh rates it printed."""
    args = json.dumps({"cfg": dataclasses.asdict(cfg), "seconds": seconds})
    with tempfile.TemporaryFile() as out:
        root = Path(__file__).resolve().parents[2]  # where the matrixd package lives
        subprocess.run([sys.executable, "-m", "matrixd.display.refresh", args], stdout=out, cwd=root,
                       stderr=subprocess.DEVNULL, timeout=seconds + 20, check=True)
        out.seek(0)
        return parse(out.read().decode("ascii", "replace"))


def auto_limit(cfg: MatrixSettings, model: str | None, data_dir: Path, measure=measure) -> tuple[int, dict]:
    """The refresh cap for this panel setup: from the cache, or measured now."""
    path = Path(data_dir) / CACHE
    key = cache_key(cfg, model)
    try:
        cached = json.loads(path.read_text(encoding="utf-8"))
        if cached.get("key") == key:
            return int(cached["limit"]), cached.get("info", {})
    except (OSError, ValueError, KeyError, TypeError):
        pass
    t = time.monotonic()
    try:
        limit, info = limit_for(measure(cfg))
    except Exception as e:  # the panel did not run: start it without a cap, measure again next time
        log.warning("refresh rate measurement failed: %s", e)
        return 0, {"error": "Messung fehlgeschlagen"}
    log.info("refresh rate measured in %.1f s: %s -> limit %s Hz", time.monotonic() - t, info, limit)
    try:
        path.write_text(json.dumps({"key": key, "limit": limit, "info": info}), encoding="utf-8")
    except OSError as e:
        log.warning("cannot write %s: %s", path, e)
    return limit, info


def _child(args: str) -> None:
    """In the child process: run the panel like the app does and let the library print its rate."""
    from PIL import Image, ImageDraw
    from rgbmatrix import RGBMatrix, RGBMatrixOptions

    a = json.loads(args)
    cfg = MatrixSettings(**a["cfg"])
    opts = RGBMatrixOptions()
    for k in ("rows", "cols", "parallel", "hardware_mapping", "gpio_slowdown", "pwm_bits",
              "pwm_lsb_nanoseconds", "pwm_dither_bits"):
        setattr(opts, k, getattr(cfg, k))
    opts.chain_length = cfg.chain_length
    opts.limit_refresh_rate_hz = 0
    opts.show_refresh_rate = 1
    opts.drop_privileges = False
    matrix = RGBMatrix(options=opts)
    canvas = matrix.CreateFrameCanvas()
    w, h = matrix.width, matrix.height
    end = time.monotonic() + a["seconds"]
    i = 0
    while time.monotonic() < end:  # dim moving content at ~30 fps, like a crossfade
        img = Image.new("RGB", (w, h))
        ImageDraw.Draw(img).rectangle((i % w, 0, i % w + w // 4, h), fill=(20, 20, 20))
        canvas.SetImage(img)
        canvas = matrix.SwapOnVSync(canvas)
        i += 1
        time.sleep(1 / 30)
    matrix.Clear()
    sys.stdout.flush()


if __name__ == "__main__":
    _child(sys.argv[1])
