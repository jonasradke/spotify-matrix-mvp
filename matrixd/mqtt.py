"""Home Assistant integration over MQTT (discovery, state, commands).

Entities (device "Matrix"):
  light       on/off + brightness (off = dark, even while music plays)
  select      Ohne Musik: Uhr / Uhr + Info / Ambient / Haustier / Abwechselnd / Dunkel (music always shows when it plays)
  switch      Automatische Helligkeit, Fortschrittsbalken, Songtext, Als Nächstes,
              Bettlicht passt zur Musik
  sensor      Musikfarbe: the cover's colour as #RRGGBB (attribute rgb), "" when no music
              plays or "Bettlicht passt zur Musik" is off; Home Assistant colours the bed light
  sensors     Bildschirm, Titel, Künstler, Album, Spotify; binary sensor Musik läuft
  image       Cover (album art URL)

Home Assistant sends weather and room climate for the "Uhr + Info" screen as JSON to
``<base>/info/set``: {"weather": {"temp", "condition", "high", "low", "night"},
"room": {"temp", "humidity", "co2"}, "light": {"lux", "room"}, "place": {"lat", "lon"}};
a part may be left out.
"light" feeds the automatic brightness: lux = daylight reaching the room (outdoor light
times how far the blinds are open), room = how bright the room lights are, 0..1.

The protocol logic (discovery payloads, state snapshot, command handling) is pure
and tested; ``MqttBridge`` only moves messages and reconnects.
"""

from __future__ import annotations

import asyncio
import colorsys
import json
import logging
import re
import socket
import time
from dataclasses import dataclass
from typing import Callable

from . import __version__
from .config import SettingsStore
from .state import AppState

log = logging.getLogger(__name__)

PUBLISH_INTERVAL = 1.0

IDLE_MODES = {"Uhr": "clock", "Uhr + Info": "clock_info", "Ambient": "ambient", "Haustier": "pet",
              "Abwechselnd": "mix", "Dunkel": "off"}
SCREEN_NAMES = {"now_playing": "Musik", "clock": "Uhr", "clock_info": "Uhr + Info", "ambient": "Ambient",
                "pet": "Haustier", "mix": "Abwechselnd", "game": "Spiel", "stats": "Musik heute",
                "countdown": "Countdown",
                "off": "Aus",
                "hello": "Startbildschirm", "test": "Testbild", "calibrate": "Panels angleichen",
                "updating": "Update", "setup": "Einrichtung"}
SPOTIFY_NAMES = {"ok": "Verbunden", "unlinked": "Nicht verbunden", "relink": "Neu verbinden",
                 "error": "Fehler", "unconfigured": "Nicht eingerichtet"}


def _name_of(mapping: dict, value) -> str:
    return next(k for k, v in mapping.items() if v == value)


@dataclass
class MqttConfig:
    host: str
    port: int = 1883
    username: str | None = None
    password: str | None = None
    node_id: str = "matrix"
    discovery_prefix: str = "homeassistant"
    web_url: str = "https://matrix.local"
    device_name: str = "Matrix"

    @property
    def base(self) -> str:
        return f"matrixd/{self.node_id}"

    @staticmethod
    def node_from_hostname(name: str | None = None) -> str:
        return re.sub(r"[^a-z0-9_]", "_", (name or socket.gethostname()).lower()) or "matrix"


def discovery(cfg: MqttConfig) -> dict[str, dict]:
    """Retained discovery config per topic."""
    b, node = cfg.base, cfg.node_id
    device = {
        "identifiers": [f"matrixd_{node}"],
        "name": cfg.device_name,
        "manufacturer": "matrixd",
        "model": "LED-Matrix",
        "sw_version": __version__,
        "configuration_url": cfg.web_url,
    }
    common = {
        "device": device,
        "availability_topic": f"{b}/status",
        "origin": {"name": "matrixd", "sw_version": __version__},
    }

    def ent(component: str, key: str, **conf) -> tuple[str, dict]:
        topic = f"{cfg.discovery_prefix}/{component}/{node}/{key}/config"
        return topic, {"unique_id": f"matrixd_{node}_{key}", **common, **conf}

    entities = [
        ent("light", "light", name=None, schema="json", command_topic=f"{b}/light/set",
            state_topic=f"{b}/light/state", brightness=True, brightness_scale=100,
            supported_color_modes=["brightness"], icon="mdi:led-strip-variant"),
        ent("select", "idle", name="Ohne Musik", options=list(IDLE_MODES), command_topic=f"{b}/idle/set",
            state_topic=f"{b}/idle/state", icon="mdi:clock-outline"),
        ent("switch", "auto_brightness", name="Automatische Helligkeit", command_topic=f"{b}/auto_brightness/set",
            state_topic=f"{b}/auto_brightness/state", icon="mdi:brightness-auto"),
        ent("switch", "lyrics", name="Songtext", command_topic=f"{b}/lyrics/set",
            state_topic=f"{b}/lyrics/state", icon="mdi:script-text-outline", entity_category="config"),
        ent("switch", "up_next", name="Als Nächstes", command_topic=f"{b}/up_next/set",
            state_topic=f"{b}/up_next/state", icon="mdi:playlist-play", entity_category="config"),
        ent("switch", "bed_light", name="Bettlicht passt zur Musik", command_topic=f"{b}/bed_light/set",
            state_topic=f"{b}/bed_light/state", icon="mdi:bed"),
        ent("sensor", "music_color", name="Musikfarbe", state_topic=f"{b}/music_color/state",
            json_attributes_topic=f"{b}/music_color/attributes", icon="mdi:palette"),
        ent("switch", "progress", name="Fortschrittsbalken", command_topic=f"{b}/progress/set",
            state_topic=f"{b}/progress/state", icon="mdi:progress-helper", entity_category="config"),
        ent("sensor", "screen", name="Bildschirm", state_topic=f"{b}/screen/state", icon="mdi:monitor"),
        ent("sensor", "track", name="Titel", state_topic=f"{b}/track/state", icon="mdi:music"),
        ent("sensor", "artist", name="Künstler", state_topic=f"{b}/artist/state", icon="mdi:account-music"),
        ent("sensor", "album", name="Album", state_topic=f"{b}/album/state", icon="mdi:album"),
        ent("sensor", "spotify", name="Spotify", state_topic=f"{b}/spotify/state", icon="mdi:spotify",
            entity_category="diagnostic"),
        ent("binary_sensor", "playing", name="Musik läuft", state_topic=f"{b}/playing/state",
            payload_on="ON", payload_off="OFF", icon="mdi:play-circle"),
        ent("image", "cover", name="Cover", url_topic=f"{b}/cover/url"),
    ]
    return dict(entities)


def retired_topics(cfg: MqttConfig) -> list[str]:
    """Retained topics of removed entities, cleared on connect (message text, mode select)."""
    return [f"{cfg.discovery_prefix}/text/{cfg.node_id}/message/config", f"{cfg.base}/message/state",
            f"{cfg.discovery_prefix}/select/{cfg.node_id}/mode/config", f"{cfg.base}/mode/state"]


def snapshot(store: SettingsStore, state: AppState, screen: str | None, t: float,
             brightness: int | None = None) -> dict[str, str]:
    """Current state per topic suffix (all retained). ``brightness``: what the panel shows
    (the automatic's value), else the setting."""
    s = store.current
    pb = state.playback
    return {
        "light/state": json.dumps({"state": "OFF" if state.switched_off else "ON",
                                   "brightness": s.display.brightness if brightness is None else brightness}),
        "auto_brightness/state": "ON" if s.display.auto_brightness else "OFF",
        "idle/state": _name_of(IDLE_MODES, s.idle.mode),
        "progress/state": "ON" if s.display.show_progress else "OFF",
        "lyrics/state": "ON" if s.display.lyrics else "OFF",
        "up_next/state": "ON" if s.display.up_next else "OFF",
        "bed_light/state": "ON" if s.display.bed_light else "OFF",
        **_music_color(s, pb),
        "screen/state": SCREEN_NAMES.get(screen or "", screen or "unbekannt"),
        "track/state": (pb.track if pb else "") or "",
        "artist/state": (pb.artist if pb else "") or "",
        "album/state": (pb.album if pb else "") or "",
        "spotify/state": SPOTIFY_NAMES.get(state.spotify_status, state.spotify_status),
        "playing/state": "ON" if pb and pb.is_playing else "OFF",
        "cover/url": (pb.art_url_large or pb.art_url) if pb else "",
    }


def light_color(rgb: tuple[int, int, int]) -> tuple[int, int, int]:
    """The cover's accent made fit for a lamp: full brightness, clearly coloured."""
    h, sat, _ = colorsys.rgb_to_hsv(*(c / 255 for c in rgb))
    # saturated: a lamp makes every colour look paler than the cover does
    r, g, b = colorsys.hsv_to_rgb(h, max(sat, 0.7) if sat > 0.08 else 0.0, 1.0)
    return round(r * 255), round(g * 255), round(b * 255)


def _music_color(s, pb) -> dict[str, str]:
    if not s.display.bed_light or pb is None or not pb.is_playing or not pb.accent:
        return {"music_color/state": "", "music_color/attributes": json.dumps({"rgb": None})}
    rgb = light_color(pb.accent)
    return {"music_color/state": "#%02X%02X%02X" % rgb, "music_color/attributes": json.dumps({"rgb": list(rgb)})}


_SWITCHES = {"auto_brightness/set": "auto_brightness", "progress/set": "show_progress", "lyrics/set": "lyrics",
             "up_next/set": "up_next", "bed_light/set": "bed_light"}


def handle_command(suffix: str, payload: str, store: SettingsStore, state: AppState,
                   now: Callable[[], float] = time.monotonic) -> bool:
    """Apply one command (topic suffix below the base). Returns True if understood."""
    payload = payload.strip()
    if suffix == "light/set":
        try:
            data = json.loads(payload)
        except ValueError:
            data = {"state": payload}
        if not isinstance(data, dict):
            return False
        if "brightness" in data:
            try:
                store.update({"display": {"brightness": int(data["brightness"])}})
            except (TypeError, ValueError):
                return False
        if str(data.get("state", "")).upper() == "OFF":
            state.switched_off = True
        elif str(data.get("state", "")).upper() == "ON":
            state.switched_off = False
        return True
    if suffix == "info/set":
        try:
            data = json.loads(payload)
        except ValueError:
            return False
        return isinstance(data, dict) and state.info.update(data, now())
    if suffix == "toast/set":
        from .screens.toast import Toast

        toast = Toast.parse(payload, now())
        if toast is not None:
            state.toast = toast
        return toast is not None
    if suffix == "idle/set" and payload in IDLE_MODES:
        store.update({"idle": {"mode": IDLE_MODES[payload]}})
        return True
    if suffix in _SWITCHES and payload in ("ON", "OFF"):
        store.update({"display": {_SWITCHES[suffix]: payload == "ON"}})
        return True
    return False


def describe_error(e: Exception) -> str:
    text = str(e)
    low = text.lower()
    if "not authori" in low or "bad user name or password" in low or "code:5" in low or "code:4" in low:
        return "Benutzername oder Passwort falsch"
    if "refused" in low or "timed out" in low or "unreachable" in low or "name or service" in low             or "nodename" in low or "getaddrinfo" in low:
        return "Server nicht erreichbar"
    return text[:120] or type(e).__name__


class MqttBridge:
    def __init__(self, cfg: MqttConfig, store: SettingsStore, state: AppState, compositor=None):
        self.cfg = cfg
        self.store = store
        self.state = state
        self.compositor = compositor
        self.status = "Verbinde…"
        self._stop = asyncio.Event()
        self._wake = asyncio.Event()
        self._last: dict[str, str] = {}
        store.on_change(lambda *_: self._wake.set())

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()

    async def run(self) -> None:
        import aiomqtt

        delay = 2.0
        while not self._stop.is_set():
            try:
                await self._session(aiomqtt)
                delay = 2.0
            except aiomqtt.MqttError as e:
                self.status = f"Fehler: {describe_error(e)}"
                log.warning("mqtt: %s (retry in %.0f s)", e, delay)
            except Exception as e:
                self.status = f"Fehler: {describe_error(e)}"
                log.exception("mqtt bridge failed (retry in %.0f s)", delay)
            if self._stop.is_set():
                break
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=delay)
            except asyncio.TimeoutError:
                pass
            delay = min(120.0, delay * 1.5)  # gentle: right after power-on the WiFi needs some seconds

    async def _session(self, aiomqtt) -> None:
        cfg, b = self.cfg, self.cfg.base
        will = aiomqtt.Will(f"{b}/status", "offline", qos=1, retain=True)
        async with aiomqtt.Client(cfg.host, cfg.port, username=cfg.username, password=cfg.password,
                                  identifier=f"matrixd-{cfg.node_id}", will=will, keepalive=30) as client:
            log.info("mqtt connected to %s:%d", cfg.host, cfg.port)
            self.status = "Verbunden"
            await self._announce(client)
            await client.subscribe(f"{b}/+/set", qos=1)
            await client.subscribe(f"{cfg.discovery_prefix}/status", qos=1)
            publisher = asyncio.create_task(self._publish_loop(client))
            stopper = asyncio.create_task(self._stop.wait())
            try:
                reader = asyncio.create_task(self._read(client))
                done, _ = await asyncio.wait({publisher, reader, stopper}, return_when=asyncio.FIRST_COMPLETED)
                for task in done:
                    if task is not stopper and task.exception():
                        raise task.exception()
                if self._stop.is_set():
                    await client.publish(f"{b}/status", "offline", qos=1, retain=True)
            finally:
                for task in (publisher, stopper):
                    task.cancel()
                if "reader" in locals():
                    reader.cancel()

    async def _announce(self, client) -> None:
        for topic, conf in discovery(self.cfg).items():
            await client.publish(topic, json.dumps(conf), qos=1, retain=True)
        for topic in retired_topics(self.cfg):  # entities that no longer exist: HA removes them
            await client.publish(topic, "", qos=1, retain=True)
        await client.publish(f"{self.cfg.base}/status", "online", qos=1, retain=True)
        self._last = {}
        self._wake.set()

    async def _read(self, client) -> None:
        b = self.cfg.base + "/"
        async for msg in client.messages:
            topic = str(msg.topic)
            payload = msg.payload.decode("utf-8", "replace") if isinstance(msg.payload, bytes) else str(msg.payload)
            if topic == f"{self.cfg.discovery_prefix}/status":
                if payload == "online":  # HA restarted: send discovery again
                    log.info("mqtt: Home Assistant came online, re-announcing")
                    await self._announce(client)
                continue
            if topic.startswith(b) and handle_command(topic[len(b):], payload, self.store, self.state):
                self._wake.set()
            else:
                log.info("mqtt: ignored %s", topic)

    async def _publish_loop(self, client) -> None:
        while True:
            screen = self.compositor.current_key if self.compositor else None
            t = time.monotonic()
            bri = self.compositor.auto.target(t) if self.compositor else None
            for suffix, value in snapshot(self.store, self.state, screen, t, bri).items():
                if self._last.get(suffix) != value:
                    await client.publish(f"{self.cfg.base}/{suffix}", value, qos=0, retain=True)
                    self._last[suffix] = value
            self._wake.clear()
            try:
                await asyncio.wait_for(self._wake.wait(), timeout=PUBLISH_INTERVAL)
            except asyncio.TimeoutError:
                pass


class MqttSupervisor:
    """Runs the bridge with the login from the web UI; restarts it when that changes."""

    def __init__(self, credentials, store: SettingsStore, state: AppState, compositor=None,
                 node_id: str | None = None, web_url: str = "https://matrix.local"):
        self.credentials = credentials
        self.store = store
        self.state = state
        self.compositor = compositor
        self.node_id = node_id or MqttConfig.node_from_hostname()
        self.web_url = web_url
        self.bridge: MqttBridge | None = None
        self._changed = asyncio.Event()
        self._stop = asyncio.Event()
        credentials.on_change(lambda old, new: self._changed.set() if _mqtt_fields(old) != _mqtt_fields(new) else None)
        # a new device name is announced to Home Assistant by reconnecting
        store.on_change(lambda old, new: self._changed.set() if old.system.name != new.system.name else None)

    @property
    def status(self) -> str:
        c = self.credentials.current
        if not (c.mqtt_enabled and c.mqtt_host):
            return "Aus"
        return self.bridge.status if self.bridge else "Verbinde…"

    def stop(self) -> None:
        self._stop.set()
        self._changed.set()

    async def run(self) -> None:
        while not self._stop.is_set():
            self._changed.clear()
            c = self.credentials.current
            task = None
            if c.mqtt_enabled and c.mqtt_host:
                cfg = MqttConfig(c.mqtt_host, c.mqtt_port, c.mqtt_user or None, c.mqtt_password or None,
                                 node_id=self.node_id, web_url=self.web_url,
                                 device_name=self.store.current.system.name)
                self.bridge = MqttBridge(cfg, self.store, self.state, self.compositor)
                task = asyncio.create_task(self.bridge.run())
            else:
                self.bridge = None
            await self._changed.wait()
            if task:
                self.bridge.stop()
                try:
                    await asyncio.wait_for(task, timeout=5)
                except (asyncio.TimeoutError, Exception):
                    task.cancel()


def _mqtt_fields(c) -> tuple:
    return (c.mqtt_enabled, c.mqtt_host, c.mqtt_port, c.mqtt_user, c.mqtt_password)
