"""Wires everything together and runs it on one asyncio loop."""

from __future__ import annotations

import asyncio
import dataclasses
import logging
import os
import signal
import socket
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path

# httpx's command-line tool pulls in rich: a second on a Pi Zero 2, never used here.
sys.modules.setdefault("httpx._main", None)
import httpx
import uvicorn

from .auth import Auth, Pairing
from .credentials import SecretStore
from .config import SettingsStore
from .display.compositor import Compositor
from .display.driver import EmulatorDriver
from .brightness import Learned
from .display.refresh import auto_limit
from .display.safe import clear_failure, start_hardware
from . import spotify_app as spotify_app_module
from .display.tuning import NAMES, PI5_UNSUPPORTED, family, pi_model, tuned
from .display.tee import TeeDriver
from .screens import default_screens
from .sources.art import ArtCache
from .sources.spotify import SpotifyClient, SpotifySource, TokenStore
from .mqtt import MqttSupervisor
from .state import AppState
from .updater import Updater
from .sources.extras import MusicExtras
from .games import Arcade
from .keep import Keep
from .pet import Pet
from .stats import ListeningStats
from .sources.rain import RainSource
from .sources.weather import WeatherSource

log = logging.getLogger("matrixd")

HELLO_SECONDS = 8
HELLO_MAX_SECONDS = 40  # ... longer after power-on, until the clock is right (the Pi has no battery clock)
ROUTES = Path("/proc/net/route")
TIME_SYNCED = Path("/run/systemd/timesync/synchronized")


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


def web_host() -> str:
    return f"{socket.gethostname().lower()}.local"


async def watch_system(state: AppState, auth: Auth | None, pairing: Pairing, updater: Updater,
                       running_file: Path, stop: asyncio.Event) -> None:
    """Keeps the panel's system screens in step with files other processes change:
    a password set over SSH ends pairing; the root update job marks 'update running'."""
    while not stop.is_set():
        if state.pairing_code is not None:
            auth.reload()
            code = None if auth.configured else pairing.code
            if code and code != state.pairing_code:
                log.info("new pairing code: %s", code)
            state.pairing_code = code
        state.updating = running_file.exists() or updater.pending()
        try:
            await asyncio.wait_for(stop.wait(), timeout=1.0)
        except asyncio.TimeoutError:
            pass


def has_network(routes: Path = ROUTES) -> bool:
    """True once there is a default route, i.e. the WiFi is up and has an address."""
    try:
        rows = [line.split() for line in routes.read_text().splitlines()[1:]]
    except OSError:
        return False
    return any(len(r) > 1 and r[1] == "00000000" for r in rows)


async def finish_boot(state: AppState, wakes, stop: asyncio.Event, routes: Path = ROUTES,
                      synced: Path = TIME_SYNCED, every: float = 0.5, limit: float = 300) -> None:
    """matrixd starts before the WiFi is up. Keep the startup screen until the clock is right
    (never a wrong time), and ask everything online again the moment the network is there."""
    if not routes.exists() or (has_network(routes) and synced.exists()):
        return  # not on Linux, or a restart long after boot
    online = has_network(routes)
    begin = time.monotonic()
    while not stop.is_set() and time.monotonic() - begin < limit:
        now = time.monotonic()
        clock_ok = synced.exists()
        music = state.playback is not None and state.playback.is_playing  # needs no clock
        if not clock_ok and not music and now < state.hello_from + HELLO_MAX_SECONDS:
            state.hello_until = max(state.hello_until, now + 3 * every)
        if not online and has_network(routes):
            online = True
            log.info("network is up")
            for wake in wakes:
                wake()
        if online and (clock_ok or now >= state.hello_from + HELLO_MAX_SECONDS):
            return
        await asyncio.sleep(every)


def load_web():
    from .web.server import create_app, create_redirect_app
    return create_app, create_redirect_app


async def run(opts: Options) -> None:
    store = SettingsStore(opts.data_dir / "settings.json")  # read only until root is dropped
    state = AppState()
    host = web_host()
    state.web_host = host
    state.hello_from = time.monotonic()
    state.hello_until = state.hello_from + HELLO_SECONDS  # logo and address after every start

    https = bool(opts.https_port and opts.certfile and opts.keyfile)
    # Bind every port while we still may be root: the matrix library drops privileges.
    main_sock = bind(opts.host, opts.https_port if https else opts.port)
    redirect_sock = bind(opts.host, opts.redirect_port) if https and opts.redirect_port else None
    # The local plain-HTTP port stays for health checks and SSH tunnels.
    local_sock = bind("127.0.0.1", opts.port) if https else None

    cfg = store.current.matrix
    preview = EmulatorDriver(cfg.width, cfg.height)
    preview.bind_loop(asyncio.get_running_loop())
    driver = preview
    model = pi_model()
    state.pi_model = NAMES.get(family(model) or "", model)
    if not opts.emulator and family(model) == "pi5":
        state.display_error = PI5_UNSUPPORTED
    elif not opts.emulator:
        # Never let the panel take the web UI down: on failure we run with the preview only.
        run_cfg, state.tuning = tuned(cfg, model)
        if run_cfg.auto_tune and run_cfg.limit_refresh_rate_hz == 0 and family(model) is not None:
            # cap the refresh just below what this panel holds reliably: no flicker from a wobbling rate
            limit, state.refresh_info = auto_limit(run_cfg, model, opts.data_dir)
            if limit:
                run_cfg = dataclasses.replace(run_cfg, limit_refresh_rate_hz=limit)
                state.tuning["limit_refresh_rate_hz"] = limit
        if state.tuning:
            log.info("auto-tuned for %s: %s", model, state.tuning)
        hardware, state.display_error = start_hardware(run_cfg, opts.priv_user, opts.data_dir)
        if hardware is not None:
            def panel_error(msg: str) -> None:
                state.display_error = msg

            driver = TeeDriver(hardware, preview, on_error=panel_error)

    # From here on we run as the unprivileged user (on the Pi): files we write belong to it.
    store.save()  # write defaults / normalised values on first start
    credentials = SecretStore(opts.data_dir / "secrets.json", env_file=opts.data_dir / ".env")
    compositor = Compositor(driver, store, state, default_screens(), fps=opts.fps)
    compositor.auto.learned = Learned(opts.data_dir / "brightness_learned.json")  # from manual changes
    panel = asyncio.create_task(compositor.run())  # light up now, the web server takes seconds to load
    create_app, create_redirect_app = await asyncio.to_thread(load_web)

    http = httpx.AsyncClient(timeout=httpx.Timeout(10, connect=5), headers={"User-Agent": "matrixd"})

    def redirect_uri() -> str:
        return credentials.current.spotify_redirect_uri or f"https://{host}/callback"

    def spotify_app(c) -> tuple[str, str]:
        # an own app from the web UI, otherwise the shared one (PKCE, no secret)
        return (c.spotify_client_id, c.spotify_client_secret) if c.spotify_client_id else (spotify_app_module.CLIENT_ID, "")

    spotify = SpotifyClient(*spotify_app(credentials.current), redirect_uri(),
                            tokens=TokenStore(opts.data_dir / "spotify_token.json"), http=http)
    spotify_source = SpotifySource(spotify, state, ArtCache(http, (preview.width, preview.height)))
    extras = MusicExtras(store, state, http, spotify, thumb=max(13, preview.width // 5))
    rain = RainSource(store, state, http)
    weather = WeatherSource(store, state, http)
    fun = Keep(opts.data_dir / "fun.json")  # the pet and the high scores
    state.pet = Pet(fun)
    state.game = Arcade(fun)
    stats = ListeningStats(opts.data_dir / "stats.json", state)
    state.stats = stats

    def on_credentials(old, new) -> None:
        spotify.client_id, spotify.client_secret = spotify_app(new)
        spotify.redirect_uri = redirect_uri()
        if spotify_app(old) != spotify_app(new):
            spotify.logout()  # a token belongs to the app it was issued for
        spotify_source.wake()

    credentials.on_change(on_credentials)
    mqtt = MqttSupervisor(credentials, store, state, compositor, web_url=f"https://{host}")
    updater = Updater(opts.data_dir, http, branch=lambda: store.current.system.branch)

    loop = asyncio.get_running_loop()
    servers: list[tuple[uvicorn.Server, socket.socket]] = []

    stopping = asyncio.Event()

    def shutdown() -> None:
        if stopping.is_set():
            return
        log.info("shutting down")
        stopping.set()
        # Last resort: if anything keeps us from exiting, end anyway so systemd starts
        # us again. A process that stopped serving but never exits takes the web UI down.
        def force_exit() -> None:
            log.error("shutdown hung; exiting")
            logging.shutdown()
            os._exit(1)

        watchdog = threading.Timer(15, force_exit)
        watchdog.daemon = True
        watchdog.start()
        compositor.stop()
        spotify_source.stop()
        extras.stop()
        rain.stop()
        weather.stop()
        stats.stop()
        mqtt.stop()
        for srv, _ in servers:
            srv.should_exit = True

    def retry_display() -> None:
        clear_failure(opts.data_dir)
        shutdown()  # systemd starts us again, and the panel is tried again

    # No login: the web UI is open to everyone on the home network (the user's choice, 2026-12-21).
    auth = None
    pairing = Pairing()
    app = create_app(store, state, preview, compositor, spotify, spotify_source, auth=auth,
                     on_restart=shutdown,  # systemd (Restart=always) starts us again
                     on_display_retry=None if opts.emulator else retry_display,
                     pairing=pairing, credentials=credentials, mqtt=mqtt, updater=updater, web_host=host,
                     ca_file=opts.certfile.parent / "ca.pem" if opts.certfile else None)

    def server(asgi, sock, **ssl) -> None:
        srv = uvicorn.Server(uvicorn.Config(asgi, log_level="warning", proxy_headers=False,
                                            timeout_graceful_shutdown=3, **ssl))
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
        await asyncio.gather(panel, spotify_source.run(), extras.run(), rain.run(), weather.run(), stats.run(), mqtt.run(),
                             finish_boot(state, (spotify_source.wake, rain.wake, weather.wake), stopping),
                             watch_system(state, auth, pairing, updater, opts.data_dir / "update-running", stopping),
                             *(srv.serve(sockets=[sock]) for srv, sock in servers))
    finally:
        await http.aclose()
        driver.close()
