# matrixd

Daemon for a 128×128 RGB LED matrix (four 64×64 panels) on a Raspberry Pi 4:
shows the album cover of what's playing on Spotify, otherwise a clock, plus
messages. Controlled through a German web UI at `https://matrix.local`.

## Layout

| Path | What |
|------|------|
| `matrixd/app.py` | wires everything together on one asyncio loop |
| `matrixd/scheduler.py` | picks the screen: message > now playing > idle (quiet hours) > off |
| `matrixd/screens/` | clock, clock + date, message, now playing, off |
| `matrixd/display/` | compositor (30 fps, crossfades), hardware driver, preview/emulator |
| `matrixd/sources/spotify.py` | OAuth, token storage, adaptive polling, album art |
| `matrixd/web/` | web UI, JSON API, live preview websocket, login |
| `matrixd/auth.py` | password hash, session cookies, login rate limit |
| `deploy/` | Pi bootstrap, deploy with rollback, systemd unit, TLS/sudo setup |

## Run locally (no hardware)

```
pip install -e .[dev]
python -m matrixd passwd --data-dir data      # once
python -m matrixd --emulator --data-dir data  # http://127.0.0.1:8080
pytest
```

## The Pi

- Hardware: Pi 4, "LED-Matrix Controller" board (hzeller active-3 clone) →
  `hardware_mapping=regular`. Panels: 2 chained per output, 2 outputs →
  `chain_length=2`, `parallel=2`; the bottom row is on output 1, so
  `parallel_reversed=true`. `gpio_slowdown=4`.
- OS: DietPi (Debian Trixie). Root SSH with keys only.
- Code in `/opt/matrixd/releases/<sha>`, `/opt/matrixd/current` points to the
  live one. Data in `/var/lib/matrixd` (settings, Spotify token, web password,
  TLS certificate, `.env`).
- `rgbmatrix` is built against Debian's `python3-pil`; the venv uses system site
  packages and must never get a pip-installed Pillow.

First setup of a fresh card (as root on the Pi, from a copy of `deploy/`):

```
bash deploy/bootstrap.sh
```

Deploy the committed `HEAD` from a PC (rolls back if the health check fails):

```
bash deploy/deploy.sh            # host defaults to matrix.local
```

Set or change the web password (logs out every session):

```
ssh -t root@matrix.local "cd /opt/matrixd/current && /opt/matrixd/venv/bin/python -m matrixd passwd --data-dir /var/lib/matrixd"
```

Spotify: put `SPOTIFY_CLIENT_ID` and `SPOTIFY_CLIENT_SECRET` into
`/var/lib/matrixd/.env`, restart the service, then "Mit Spotify verbinden" in the
web UI. The Spotify app must have `https://matrix.local/callback` as redirect URI.

Logs: `journalctl -u matrixd -f`. Plain HTTP for SSH tunnels stays on
`127.0.0.1:8080` on the Pi.
