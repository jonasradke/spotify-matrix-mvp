# Matrix

Shows the album cover of what's playing on Spotify on an RGB LED matrix, a clock
when nothing plays, and messages. Runs on a Raspberry Pi; everything is set up and
controlled in the browser at `https://<name>.local` (German UI).

## Install on a new Pi

On a fresh DietPi or Raspberry Pi OS (Bookworm or newer), as root:

```
curl -fsSL https://raw.githubusercontent.com/jonasradke/spotify-matrix-mvp/main/deploy/install.sh | bash
```

Then open `https://<hostname>.local` (accept the certificate warning once):

1. The panel shows a 6-digit code: enter it and choose a password.
2. **Einrichtung → Panel**: pick the panel type.
3. **Einrichtung → Spotify**: the page walks you through creating the free Spotify
   app (it shows the exact redirect address to copy), then sign in with Spotify.
4. Optional: **Einrichtung → Home Assistant** (MQTT). The panel then appears as a
   device with a light, mode, message, and now-playing sensors.

## Updates

**System → Updates** checks GitHub (`main` by default) and installs with one click,
or automatically at night. A root systemd job (`deploy/update.sh`) installs, checks
that the new version starts, and otherwise goes back to the previous one. Updates
never install an older version than the one running.

Installs of the old version (`main.py` / `web_ui.py`) move over by themselves:
their update button pulls this code, and `main.py` then installs the new version in
the background while the old one keeps running. Spotify login, keys, settings and
the certificate are kept. Progress: `/var/log/matrixd-migrate.log`.

## Layout

| Path | What |
|------|------|
| `matrixd/app.py` | wires everything together on one asyncio loop |
| `matrixd/scheduler.py` | picks the screen: update > setup code > message > forced mode > music > clock > off |
| `matrixd/screens/` | clock, date, message, now playing, setup code, update |
| `matrixd/display/` | compositor (30 fps, crossfades), hardware driver, preview |
| `matrixd/sources/spotify.py` | OAuth, token storage, adaptive polling, album art |
| `matrixd/mqtt.py` | Home Assistant discovery, state and commands |
| `matrixd/web/` | web UI, JSON API, live preview websocket, login and setup |
| `matrixd/auth.py`, `credentials.py` | password, sessions, pairing code; keys entered in the UI |
| `matrixd/updater.py` | installed version, GitHub check, update request |
| `matrixd/legacy.py`, `main.py` | move from the old version |
| `deploy/` | installer, bootstrap, update job, systemd units |

On the Pi: code in `/opt/matrixd/app` (git checkout), Python environment in
`/opt/matrixd/venv`, data in `/var/lib/matrixd`. The service runs as root only long
enough to set up the GPIO and the ports, then as the `matrix` user. `rgbmatrix` is
built against Debian's `python3-pil`; never pip-install Pillow into the venv.

## Development

```
pip install -e .[dev]
python -m matrixd --emulator --data-dir data    # http://127.0.0.1:8080, code in the log
pytest
bash deploy/deploy.sh [host]                    # push HEAD to a panel and install it
```

Logs on the Pi: `journalctl -u matrixd -f`; updates: `journalctl -u matrixd-update`.
