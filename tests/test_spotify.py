import asyncio
import json
from io import BytesIO
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from PIL import Image

from matrixd.config import Settings, SettingsStore
from matrixd.screens import RenderContext
from matrixd.screens.now_playing import NowPlayingScreen
from matrixd.sources.art import ArtCache, accent_color
from matrixd.sources.spotify import (
    POLL_IDLE, POLL_PAUSED, POLL_PLAYING, SpotifyAuthError, SpotifyClient, SpotifySource, TokenStore,
    next_poll_delay, parse_playback,
)
from matrixd.state import AppState, Playback


def run(coro):
    return asyncio.run(coro)


def png(color, size=(300, 300)) -> bytes:
    buf = BytesIO()
    Image.new("RGB", size, color).save(buf, "PNG")
    return buf.getvalue()


def player(is_playing=True, progress=10_000, duration=200_000, track="t1", art="https://i/a1"):
    return {
        "is_playing": is_playing,
        "progress_ms": progress,
        "item": {
            "type": "track", "id": track, "name": "Song " + track, "duration_ms": duration,
            "artists": [{"name": "A"}, {"name": "B"}],
            "album": {"name": "Alb", "images": [
                {"url": art + "-640", "width": 640}, {"url": art, "width": 64}, {"url": art + "-300", "width": 300}]},
        },
    }


class FakeSpotify:
    """httpx MockTransport handler emulating the parts of the Spotify API we use."""

    def __init__(self):
        self.playback = player()
        self.status = 200
        self.calls = []
        self.refresh_ok = True
        self.access = "A1"

    def __call__(self, req: httpx.Request) -> httpx.Response:
        self.calls.append((req.method, req.url.path))
        if req.url.host == "accounts.spotify.com":
            form = parse_qs(req.content.decode())
            if form["grant_type"] == ["authorization_code"]:
                return httpx.Response(200, json={"access_token": "A1", "refresh_token": "R1", "expires_in": 3600})
            if not self.refresh_ok:
                return httpx.Response(400, json={"error": "invalid_grant"})
            self.access = "A2"
            return httpx.Response(200, json={"access_token": "A2", "expires_in": 3600})
        if req.url.host == "i":
            return httpx.Response(200, content=png((220, 40, 40)))
        if req.headers.get("Authorization") != f"Bearer {self.access}":
            return httpx.Response(401)
        if req.url.path == "/v1/me/player":
            if self.status == 429:
                return httpx.Response(429, headers={"Retry-After": "7"})
            if self.playback is None:
                return httpx.Response(204)
            return httpx.Response(self.status, json=self.playback)
        if req.url.path.startswith("/v1/me/player/"):
            return httpx.Response(204)
        return httpx.Response(404)


def make(tmp_path, fake=None, token=True, now=1000.0):
    fake = fake or FakeSpotify()
    http = httpx.AsyncClient(transport=httpx.MockTransport(fake))
    tokens = TokenStore(tmp_path / "tok.json")
    if token:
        tokens.save({"access_token": "A1", "refresh_token": "R1", "expires_at": now + 3600})
    client = SpotifyClient("id", "secret", "https://matrix.local/callback", tokens, http, now=lambda: now)
    return fake, http, client


def test_parse_playback_picks_images_and_joins_artists():
    pb = parse_playback(player(), fetched_at=5.0)
    assert pb.art_url == "https://i/a1" and pb.art_url_large == "https://i/a1-640"
    assert pb.artist == "A, B" and pb.track == "Song t1" and pb.last_playing == 5.0
    assert parse_playback(None, 0) is None
    assert parse_playback({"is_playing": False, "item": None}, 0) is None


def test_progress_is_interpolated_and_clamped():
    pb = Playback(duration_ms=10_000, progress_ms=4_000, fetched_at=100.0, is_playing=True)
    assert pb.progress_at(102.5) == 6_500
    assert pb.progress_at(200.0) == 10_000
    pb.is_playing = False
    assert pb.progress_at(150.0) == 4_000


def test_poll_delay_adapts():
    assert next_poll_delay(None, 0) == POLL_IDLE
    assert next_poll_delay(Playback(is_playing=False), 0) == POLL_IDLE  # never played: relaxed
    # music a minute ago: keep checking fast, so a resume shows within ~2 s
    assert next_poll_delay(Playback(is_playing=False), 100, last_active=40) == POLL_PAUSED < POLL_IDLE
    assert next_poll_delay(None, 100, last_active=40) == POLL_PAUSED
    assert next_poll_delay(None, 10_000, last_active=40) == POLL_IDLE  # long quiet: back to relaxed
    assert POLL_PLAYING <= 2 and POLL_PAUSED <= 2
    assert next_poll_delay(Playback(is_playing=True, duration_ms=300_000, progress_ms=0), 0) == POLL_PLAYING
    # track ends in 1.5 s -> poll just after that, not 4 s later
    d = next_poll_delay(Playback(is_playing=True, duration_ms=10_000, progress_ms=8_500, fetched_at=0), 0)
    assert 1.5 < d < 2.5


def test_login_flow_checks_state(tmp_path):
    fake, http, client = make(tmp_path, token=False)
    assert not client.linked
    url = client.authorize_url()
    q = parse_qs(urlparse(url).query)
    assert q["redirect_uri"] == ["https://matrix.local/callback"]
    with pytest.raises(SpotifyAuthError):
        run(client.finish_login("code", "wrong-state"))
    run(client.finish_login("code", q["state"][0]))
    assert client.linked
    assert json.loads((tmp_path / "tok.json").read_text())["refresh_token"] == "R1"
    with pytest.raises(SpotifyAuthError):  # state is single-use
        run(client.finish_login("code", q["state"][0]))


def test_401_triggers_one_refresh(tmp_path):
    fake, http, client = make(tmp_path)
    fake.access = "A2"  # server no longer accepts A1; a refresh yields A2
    data = run(client.current_playback())
    assert data["item"]["id"] == "t1"
    assert ("POST", "/api/token") in fake.calls


def test_rejected_refresh_unlinks(tmp_path):
    fake, http, client = make(tmp_path)
    fake.access, fake.refresh_ok = "other", False
    state = AppState()
    src = SpotifySource(client, state, ArtCache(http))
    delay = run(src.poll_once())
    assert state.spotify_status == "relink" and not client.linked and delay == 3600
    assert not (tmp_path / "tok.json").exists()


def test_source_updates_state_and_loads_art(tmp_path):
    fake, http, client = make(tmp_path)
    state = AppState()
    t = [50.0]
    src = SpotifySource(client, state, ArtCache(http), clock=lambda: t[0])

    async def go():
        await src.poll_once()
        await asyncio.gather(*src._tasks)  # let the art download finish
        return state.playback

    pb = run(go())
    assert state.spotify_status == "ok"
    assert pb.track == "Song t1" and pb.art is not None and pb.art.size == (64, 64)
    assert pb.accent[0] > 150 and pb.accent[1] < 100  # red cover -> red accent


def test_source_handles_429_and_nothing_playing(tmp_path):
    fake, http, client = make(tmp_path)
    state = AppState()
    src = SpotifySource(client, state, ArtCache(http))
    fake.status = 429
    assert run(src.poll_once()) == 7.0
    assert state.spotify_status == "error"
    fake.status, fake.playback = 200, None
    assert run(src.poll_once()) == POLL_IDLE
    assert state.playback is None and state.spotify_status == "ok"


def test_pause_keeps_grace_timer(tmp_path):
    fake, http, client = make(tmp_path)
    state = AppState()
    t = [10.0]
    src = SpotifySource(client, state, ArtCache(http), clock=lambda: t[0])
    run(src.poll_once())
    t[0] = 14.0
    fake.playback = player(is_playing=False)
    run(src.poll_once())
    assert state.playback.is_playing is False and abs(state.playback.last_playing - 10.025) < 1e-9  # stamped at sending


def test_accent_color_ignores_black_and_white():
    img = Image.new("RGB", (64, 64), (0, 0, 0))
    img.paste((30, 120, 230), (0, 0, 20, 64))
    img.paste((255, 255, 255), (20, 0, 40, 64))
    r, g, b = accent_color(img)
    assert b > r and b > g


def test_now_playing_renders_art_and_progress():
    art = Image.new("RGB", (64, 64), (0, 0, 255))
    pb = Playback(track="X", art=art, art_url="u", duration_ms=1000, progress_ms=500, fetched_at=0, is_playing=True)
    settings = Settings().merged({"display": {"show_progress": True, "progress_color": "#00FF00"}})
    ctx = RenderContext(64, 64, None, 0.0, settings, AppState(playback=pb))
    img = NowPlayingScreen().render(ctx)
    assert img.getpixel((10, 10)) == (0, 0, 255)
    assert img.getpixel((10, 63)) == (0, 255, 0)
    assert img.getpixel((40, 63)) == (0, 0, 255)  # past 50 %


def test_now_playing_without_art_shows_title():
    pb = Playback(track="Hallo", artist="Welt", is_playing=True)
    ctx = RenderContext(64, 64, None, 0.0, Settings(), AppState(playback=pb))
    img = NowPlayingScreen().render(ctx)
    assert img.getbbox() is not None


def test_next_song_keeps_old_cover_while_new_one_loads():
    from matrixd.screens.now_playing import ART_FADE_S, ART_WAIT_S

    screen = NowPlayingScreen()
    blue = Image.new("RGB", (64, 64), (0, 0, 255))
    st = AppState(playback=Playback(track="A", track_id="a", art=blue, art_url="u1", is_playing=True))
    screen.render(RenderContext(64, 64, None, 0.0, Settings(), st))
    st.playback = Playback(track="B", track_id="b", art_url="u2", is_playing=True)  # cover not here yet
    for t in (0.5, 1.0, ART_WAIT_S - 0.1):
        assert screen.render(RenderContext(64, 64, None, t, Settings(), st)).getpixel((5, 5)) == (0, 0, 255)
    st.playback.art = Image.new("RGB", (64, 64), (255, 0, 0))
    t = ART_WAIT_S
    screen.render(RenderContext(64, 64, None, t, Settings(), st))
    img = screen.render(RenderContext(64, 64, None, t + ART_FADE_S + 0.1, Settings(), st))
    assert img.getpixel((5, 5)) == (255, 0, 0)


def test_api_now_playing_and_commands(tmp_path):
    from fastapi.testclient import TestClient

    from matrixd.display.driver import EmulatorDriver
    from matrixd.web.server import create_app

    fake, http, client = make(tmp_path)
    state = AppState(playback=Playback(track="T", artist="A", duration_ms=1000, is_playing=True))
    app = create_app(SettingsStore(tmp_path / "s.json"), state, EmulatorDriver(), None, client, None)
    with TestClient(app) as c:
        j = c.get("/api/now_playing").json()
        assert j["track_name"] == "T" and j["is_playing"] is True
        assert c.post("/api/playback", json={"cmd": "next"}).status_code == 200
        assert c.post("/api/playback", json={"cmd": "rm -rf"}).status_code == 422
        r = c.get("/spotify/login", follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"].startswith("https://accounts.spotify.com/authorize")
        assert c.get("/callback?error=access_denied", follow_redirects=False).headers["location"] == "/?spotify=error"


def test_pkce_login_without_secret(tmp_path):
    """The shared app has no secret: the login proves itself with a one-time PKCE key."""
    import base64
    import hashlib

    forms = []

    class Recorder(FakeSpotify):
        def __call__(self, req):
            if req.url.host == "accounts.spotify.com":
                forms.append((dict(req.headers), parse_qs(req.content.decode())))
            return super().__call__(req)

    fake, http, client = make(tmp_path, fake=Recorder(), token=False)
    client.client_secret = ""
    assert client.configured and client.pkce
    q = parse_qs(urlparse(client.authorize_url()).query)
    assert q["code_challenge_method"] == ["S256"]
    run(client.finish_login("code", q["state"][0]))
    headers, form = forms[-1]
    assert "authorization" not in {k.lower() for k in headers}
    assert form["client_id"] == ["id"]
    challenge = base64.urlsafe_b64encode(hashlib.sha256(form["code_verifier"][0].encode()).digest()).rstrip(b"=").decode()
    assert q["code_challenge"] == [challenge]
    run(client._access_token(force_refresh=True))
    assert forms[-1][1]["client_id"] == ["id"] and forms[-1][1]["grant_type"] == ["refresh_token"]


def test_profile_is_cached_and_cleared(tmp_path):
    class WithMe(FakeSpotify):
        def __call__(self, req):
            if req.url.path == "/v1/me":
                self.calls.append(("GET", "/v1/me"))
                return httpx.Response(200, json={"id": "u1", "display_name": "Jonas", "product": "premium",
                                                 "images": [{"url": "https://i/big", "width": 300},
                                                            {"url": "https://i/small", "width": 64}]})
            return super().__call__(req)

    fake, http, client = make(tmp_path, fake=WithMe())
    p = run(client.profile())
    assert p == {"name": "Jonas", "image": "https://i/small", "product": "premium", "url": None}
    run(client.profile())
    assert fake.calls.count(("GET", "/v1/me")) == 1
    client.logout()
    assert run(client.profile()) is None
