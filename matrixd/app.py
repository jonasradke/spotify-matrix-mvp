"""Wires everything together and runs it on one asyncio loop."""

from __future__ import annotations

import asyncio
import logging
import signal
import socket
from dataclasses import dataclass
from pathlib import Path

import httpx
import uvicorn

from .auth import Auth
from .config import SettingsStore
from .display.compositor import Compositor
from .display.driver import EmulatorDriver
from .display.tee import TeeDriver
from .envfile import first_env, load_env
from .screens import default_screens
from .sources.art import ArtCache
from .sources.spotify import SpotifyClient, SpotifySource, TokenStore
from .state import AppState
from .web.server import create_app, create_redirect_app

log = logging.getLogger("matrixd")


@dataclass
class Options:
    data_dir: Path
    emulator: bool = False
    host: str = "127.0.0.1"
    port: int = 8080
    fps: int = 30
    priv_user: str | None = "matrix"
    https_port: int | None = None  # set together with certfile/keyfile to serve HTTPS
    redirect_port: int | None = None  # plain HTTP port that redirects to HTTPS
    certfile: Path | None = None
    keyfile: Path | None = None


def bind(host: str, port: int) -> socket.socket:
    """Bind a listening socket now, so low ports work before root is dropped."""
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    sock = socket.socket(family, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind((host, port))
    sock.listen(128)
    sock.set_inheritable(True)
    return sock


async def run(opts: Options) -> None:
    load_env(opts.data_dir / ".env")
    store = SettingsStore(opts.data_dir / "settings.json")
    store.save()  # write defaults / normalised values on first start
    state = AppState()

    https = bool(opts.https_port and opts.certfile and opts.keyfile)
    # Bind every port while we still may be root: the matrix library drops privileges.
    main_sock = bind(opts.host, opts.https_port if https else opts.port)
    redirect_sock = bind(opts.host, opts.redirect_port) if https and opts.redirect_port else None
    # The local plain-HTTP port stays for health checks and SSH tunnels.
    local_sock = bind("127.0.0.1", opts.port) if https else None

    cfg = store.current.matrix
    preview = EmulatorDriver(cfg.width, cfg.height)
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

    loop = asyncio.get_running_loop()
    servers: list[tuple[uvicorn.Server, socket.socket]] = []

    def shutdown() -> None:
        log.info("shutting down")
        compositor.stop()
        spotify_source.stop()
        for srv, _ in servers:
            srv.should_exit = True

    auth = Auth(opts.data_dir / "auth.json")
    if not auth.configured:
        log.warning("no web password set: run `python -m matrixd passwd --data-dir %s`", opts.data_dir)
    app = create_app(store, state, preview, compositor, spotify, spotify_source, auth=auth,
                     on_restart=shutdown)  # systemd (Restart=always) starts us again

    def server(asgi, sock, **ssl) -> None:
        srv = uvicorn.Server(uvicorn.Config(asgi, log_level="warning", proxy_headers=False, **ssl))
        srv.install_signal_handlers = lambda: None  # we handle signals ourselves
        servers.append((srv, sock))

    if https:
        server(app, main_sock, ssl_certfile=str(opts.certfile), ssl_keyfile=str(opts.keyfile))
        server(app, local_sock)
        if redirect_sock:
            server(create_redirect_app(opts.https_port), redirect_sock)
    else:
        server(app, main_sock)

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, shutdown)
        except (NotImplementedError, RuntimeError):  # Windows
            signal.signal(sig, lambda *_: loop.call_soon_threadsafe(shutdown))

    log.info("matrixd running: %s, %s", "emulator" if opts.emulator else "hardware",
             f"https://{opts.host}:{opts.https_port}" if https else f"http://{opts.host}:{opts.port}")
    try:
        await asyncio.gather(compositor.run(), spotify_source.run(),
                             *(srv.serve(sockets=[sock]) for srv, sock in servers))
    finally:
        await http.aclose()
        driver.close()
