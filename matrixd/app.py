"""Wires everything together and runs it on one asyncio loop."""

from __future__ import annotations

import asyncio
import logging
import signal
from dataclasses import dataclass
from pathlib import Path

import httpx
import uvicorn

from .config import SettingsStore
from .display.compositor import Compositor
from .display.driver import EmulatorDriver
from .display.tee import TeeDriver
from .envfile import first_env, load_env
from .screens import default_screens
from .sources.art import ArtCache
from .sources.spotify import SpotifyClient, SpotifySource, TokenStore
from .state import AppState
from .web.server import create_app

log = logging.getLogger("matrixd")


@dataclass
class Options:
    data_dir: Path
    emulator: bool = False
    host: str = "127.0.0.1"
    port: int = 8080
    fps: int = 30
    priv_user: str | None = "matrix"


async def run(opts: Options) -> None:
    load_env(opts.data_dir / ".env")
    store = SettingsStore(opts.data_dir / "settings.json")
    store.save()  # write defaults / normalised values on first start
    state = AppState()

    cfg = store.current.matrix
    preview = EmulatorDriver(cfg.cols * cfg.chain_length, cfg.rows * cfg.parallel)
    preview.bind_loop(asyncio.get_running_loop())
    if opts.emulator:
        driver = preview
    else:
        from .display.driver import HardwareDriver

        driver = TeeDriver(HardwareDriver(cfg, opts.priv_user), preview)

    compositor = Compositor(driver, store, state, default_screens(), fps=opts.fps)

    http = httpx.AsyncClient(timeout=httpx.Timeout(10, connect=5), headers={"User-Agent": "matrixd"})
    spotify = SpotifyClient(
        client_id=first_env("SPOTIFY_CLIENT_ID", "SPOTIPY_CLIENT_ID"),
        client_secret=first_env("SPOTIFY_CLIENT_SECRET", "SPOTIPY_CLIENT_SECRET"),
        redirect_uri=first_env("SPOTIFY_REDIRECT_URI", "SPOTIPY_REDIRECT_URI", default="https://matrix.local/callback"),
        tokens=TokenStore(opts.data_dir / "spotify_token.json"),
        http=http,
    )
    if not spotify.configured:
        log.warning("Spotify client ID/secret missing: put them in %s", opts.data_dir / ".env")
    spotify_source = SpotifySource(spotify, state, ArtCache(http, (preview.width, preview.height)))

    app = create_app(store, state, preview, compositor, spotify, spotify_source)
    server = uvicorn.Server(uvicorn.Config(app, host=opts.host, port=opts.port, log_level="warning"))
    server.install_signal_handlers = lambda: None  # we handle signals ourselves

    loop = asyncio.get_running_loop()

    def shutdown() -> None:
        log.info("shutting down")
        compositor.stop()
        spotify_source.stop()
        server.should_exit = True

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, shutdown)
        except (NotImplementedError, RuntimeError):  # Windows
            signal.signal(sig, lambda *_: loop.call_soon_threadsafe(shutdown))

    log.info("matrixd running: %s on http://%s:%d", "emulator" if opts.emulator else "hardware", opts.host, opts.port)
    try:
        await asyncio.gather(compositor.run(), spotify_source.run(), server.serve())
    finally:
        await http.aclose()
        driver.close()
