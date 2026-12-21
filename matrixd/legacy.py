"""Import an install of the old version (main.py + web_ui.py) into the new data folder.

  python3 -m matrixd.legacy <old checkout> <data dir>

Standard library only: it runs before the new environment exists. Takes over
  settings.json  -> settings (display, idle, panel geometry; old mapping adafruit-hat-pwm)
  .env           -> Spotify app keys (secrets.json)
  .cache         -> Spotify login (spotify_token.json), so nobody has to log in again
  cert.pem/key.pem -> TLS certificate, so browsers that accepted it keep doing so
"""

from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path

from .config import SettingsStore
from .credentials import SecretStore

OLD_MAPPING = "adafruit-hat-pwm"  # hard-coded in the old main.py


def convert_settings(old: dict) -> dict:
    """Old flat settings.json -> new nested settings patch."""
    g = old.get
    return {
        "display": {
            "brightness": g("brightness", 100),
            "show_progress": g("show_progress", False),
            "progress_color": g("progress_color", "#1ED760"),
        },
        "idle": {
            "mode": g("idle_mode", "clock"),
            "color": g("idle_color", "#1ED760"),
            "quiet_start": g("idle_block_start", "00:00"),
            "quiet_end": g("idle_block_end", "00:00"),
        },
        "matrix": {
            "rows": g("matrix_rows", 64),
            "cols": g("matrix_cols", 64),
            "chain_length": g("chain_length", 1),
            "parallel": g("parallel", 1),
            "hardware_mapping": OLD_MAPPING,
            "parallel_reversed": False,
            "gpio_slowdown": g("gpio_slowdown", 1),
            "pwm_lsb_nanoseconds": g("pwm_lsb_nanoseconds", 75),
            # the old app capped every panel at 165 Hz; 0 lets matrixd measure what this one holds
            "limit_refresh_rate_hz": 0,
            "show_refresh_rate": g("show_refresh_rate", False),
        },
    }


def convert_token(cache: dict) -> dict | None:
    """spotipy .cache -> our token file (same fields we use)."""
    if not cache.get("refresh_token"):
        return None
    return {
        "access_token": cache.get("access_token", ""),
        "refresh_token": cache["refresh_token"],
        "expires_at": float(cache.get("expires_at") or 0),  # 0 = refresh on first use
    }


def _write_private(path: Path, data: dict) -> None:
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f)
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def import_legacy(old_dir: Path, data_dir: Path) -> list[str]:
    old_dir, data_dir = Path(old_dir), Path(data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)
    done: list[str] = []

    store = SettingsStore(data_dir / "settings.json")
    try:
        old = json.loads((old_dir / "settings.json").read_text(encoding="utf-8"))
        if isinstance(old, dict):
            store.update(convert_settings(old))
            done.append("settings")
    except (OSError, ValueError):
        # No old settings: still use the old panel defaults (1 panel, Adafruit HAT).
        store.update(convert_settings({}))
        done.append("settings (defaults)")

    creds = SecretStore(data_dir / "secrets.json", env_file=old_dir / ".env")
    if creds.current.spotify_client_id:
        done.append("spotify keys")

    try:
        token = convert_token(json.loads((old_dir / ".cache").read_text(encoding="utf-8")))
        if token:
            _write_private(data_dir / "spotify_token.json", token)
            done.append("spotify login")
    except (OSError, ValueError):
        pass

    cert, key = old_dir / "cert.pem", old_dir / "key.pem"
    tls = data_dir / "tls"
    if cert.is_file() and key.is_file() and not (tls / "cert.pem").exists():
        tls.mkdir(exist_ok=True)
        shutil.copyfile(cert, tls / "cert.pem")
        shutil.copyfile(key, tls / "key.pem")
        os.chmod(tls / "key.pem", 0o600)
        done.append("certificate")
    return done


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    done = import_legacy(Path(argv[0]), Path(argv[1]))
    print("imported: " + (", ".join(done) or "nothing"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

