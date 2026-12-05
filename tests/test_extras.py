import asyncio
from datetime import datetime, timedelta, timezone

from PIL import Image

from matrixd import fonts
from matrixd.config import Settings, SettingsStore
from matrixd.mqtt import handle_command, light_color, snapshot
from matrixd.screens import RenderContext
from matrixd.screens.ambient import AmbientScreen
from matrixd.screens.info import InfoScreen
from matrixd.screens.now_playing import NowPlayingScreen
from matrixd.scheduler import choose_screen
from matrixd.sources.extras import MusicExtras, parse_lrc
from matrixd.sources.rain import Rain, parse, where
from matrixd.state import AppState, Lyrics, Playback, UpNext


def lit(img):
    return sum(1 for p in img.get_flattened_data() if p != (0, 0, 0))


def test_ambient_styles_draw_and_are_chosen(tmp_path):
    for style in ("lava", "stars", "life"):
        s = Settings.from_dict({"idle": {"mode": "ambient", "ambient": style}})
        st = AppState()
        assert choose_screen(s, st, datetime(2026, 1, 1, 12), 100.0) == "ambient"
        screen = AmbientScreen()
        img = None
        for i in range(40):
            img = screen.render(RenderContext(128, 128, datetime.now(), i / 20, s, st))
        assert img.size == (128, 128) and lit(img) > 20, style
    assert Settings.from_dict({"idle": {"ambient": "disco"}}).idle.ambient == "lava"


def test_lrc_parsing_and_lines():
    lines = parse_lrc("[ar:x]\n[00:01.50] One\n[00:10.00][01:00.00] Chorus\n[00:05.0]\nnot a line")
    assert lines == [(1500, "One"), (5000, ""), (10000, "Chorus"), (60000, "Chorus")]
    lyr = Lyrics("t", lines)
    assert lyr.line_at(0) == (-1, "")
    assert lyr.line_at(2000) == (0, "One")
    assert lyr.line_at(7000) == (1, "")
    assert lyr.line_at(99999) == (3, "Chorus")


def _playing(progress, art=True):
    img = Image.new("RGB", (64, 64), (200, 40, 40))
    return Playback(track_id="a", track="T", artist="A", art=img if art else None, art_url="u",
                    duration_ms=180000, progress_ms=progress, fetched_at=0.0, is_playing=True, accent=(200, 40, 40))


def test_lyrics_and_up_next_overlays():
    fonts.use("modern")
    st = AppState()
    st.lyrics = Lyrics("a", [(29000, "Hallo Welt")])
    st.up_next = UpNext("a", "Next song", "Someone", None)
    plain = Settings.from_dict({"display": {"show_progress": False}})
    both = Settings.from_dict({"display": {"show_progress": False, "lyrics": True, "up_next": True}})
    st.playback = _playing(30000)
    def settled(settings, t0):
        screen, img = NowPlayingScreen(), None
        for i in range(12):  # lyrics fade in: look once they are there
            img = screen.render(RenderContext(64, 64, datetime.now(), t0 + i / 10, settings, st))
        return img

    base = settled(plain, 1.0)
    with_lyrics = settled(both, 1.0)
    assert base.getpixel((32, 10)) == with_lyrics.getpixel((32, 10))  # the cover stays
    assert base.crop((0, 44, 64, 64)).tobytes() != with_lyrics.crop((0, 44, 64, 64)).tobytes()
    # last 10 s: the next song replaces the lyrics
    st.playback = _playing(175000)
    nxt = settled(both, 5.0)
    assert nxt.crop((0, 40, 64, 64)).tobytes() != with_lyrics.crop((0, 40, 64, 64)).tobytes()
    st.up_next = UpNext("other-track", "Next song", "Someone", None)  # stale: belongs to another song
    stale = settled(both, 5.0)
    assert stale.crop((0, 40, 64, 64)).tobytes() != nxt.crop((0, 40, 64, 64)).tobytes()


def test_lyrics_leave_no_bright_strip_at_the_bottom():
    fonts.use("modern")
    st = AppState()
    st.lyrics = Lyrics("a", [(29000, "Hallo Welt")])
    st.playback = _playing(30000)
    for size, progress in ((64, False), (128, False), (128, True)):
        settings = Settings.from_dict({"display": {"show_progress": progress, "lyrics": True}})
        st.playback.art = Image.new("RGB", (size, size), (200, 40, 40))
        screen = NowPlayingScreen()
        for i in range(12):
            img = screen.render(RenderContext(size, size, datetime.now(), 1.0 + i / 10, settings, st))
        k = size // 64
        last = size - 1 - (k if progress else 0)  # the last cover row (above the bar)
        assert max(img.getpixel((x, last))[0] for x in range(size)) < 100, (size, progress)


def test_small_font_has_umlauts():
    f = fonts.family("modern")["5x8"]
    for ch in "äöüÄÖÜß":
        assert any(f.glyphs[ch]), ch


class FakeHttp:
    def __init__(self, routes):
        self.routes = routes
        self.calls = []

    async def get(self, url, params=None, timeout=None):
        self.calls.append((url, params))
        status, body = self.routes.get(url.rsplit("/", 1)[-1], (404, {}))

        class R:
            status_code = status
            content = b"x"

            def json(self):
                return body

            def raise_for_status(self):
                pass
        return R()


def test_lyrics_fetch_falls_back_to_search(tmp_path):
    store = SettingsStore(tmp_path / "s.json")
    store.update({"display": {"lyrics": True}})
    http = FakeHttp({"get": (404, {}), "search": (200, [
        {"duration": 100, "syncedLyrics": "[00:01.00] wrong length"},
        {"duration": 181, "syncedLyrics": "[00:02.00] right"}])})
    st = AppState()
    st.playback = _playing(1000)
    ex = MusicExtras(store, st, http)
    asyncio.run(ex.tick())
    assert st.lyrics.track_id == "a" and st.lyrics.lines == [(2000, "right")]
    asyncio.run(ex.tick())  # same track: no new request
    assert len(http.calls) == 2


def test_rain_radar_parse_and_summary():
    t0 = datetime(2026, 7, 1, 14, 0, tzinfo=timezone.utc)
    values = [0, 0, 0, 3, 10, 40, 0, 5, 0, 0, 0, 0]  # 0.01 mm / 5 min
    data = {"latlon_position": {"x": 0.2, "y": 0.1},
            "radar": [{"timestamp": (t0 + timedelta(minutes=5 * i)).isoformat(), "precipitation_5": [[v]]}
                      for i, v in enumerate(values)]}
    rain = Rain(parse(data), 0.0)
    assert abs(rain.slots[3][1] - 0.36) < 1e-9
    r = rain.summary(t0 + timedelta(minutes=1))
    assert r["now"] is False and r["start"] == t0 + timedelta(minutes=15)
    assert r["end"] == t0 + timedelta(minutes=40)  # the one dry slot at 14:30 is only a gap
    assert r["heavy"] is True  # 40 -> 4.8 mm/h
    assert rain.summary(t0 + timedelta(minutes=22))["now"] is True
    assert rain.summary(t0 + timedelta(minutes=45)) is None


def test_rain_row_on_info_screen():
    fonts.use("modern")
    s = Settings.from_dict({"idle": {"mode": "clock_info"}})
    st = AppState()
    now = datetime.now().astimezone()
    start = now.astimezone(timezone.utc).replace(second=0, microsecond=0) + timedelta(minutes=20)
    st.rain = Rain([(start + timedelta(minutes=5 * i), 2.0 if i < 3 else 0.0) for i in range(6)], 0.0)
    ctx = RenderContext(64, 64, now.replace(tzinfo=None), 1.0, s, st)
    icon, _, main, side = InfoScreen.rain_row(ctx)
    assert icon == "rain" and main in ("in 15 min", "in 20 min") and side.startswith("bis ")
    s_off = Settings.from_dict({"idle": {"mode": "clock_info", "rain": False}})
    assert InfoScreen.rain_row(RenderContext(64, 64, now.replace(tzinfo=None), 1.0, s_off, st)) is None


def test_place_from_settings_or_home_assistant():
    st = AppState()
    s = Settings()
    assert where(s, st, 0.0) is None
    st.info.update({"place": {"lat": 52.5, "lon": 13.4}}, 0.0)
    assert where(s, st, 1.0) == (52.5, 13.4)
    s2 = Settings.from_dict({"system": {"latitude": 48.1, "longitude": 11.6}})
    assert where(s2, st, 1.0) == (48.1, 11.6)


def test_music_colour_for_the_bed_light(tmp_path):
    store = SettingsStore(tmp_path / "s.json")
    st = AppState()
    st.playback = _playing(1000)
    assert snapshot(store, st, "now_playing", 0.0)["music_color/state"] == ""  # off by default
    assert handle_command("bed_light/set", "ON", store, st)
    snap = snapshot(store, st, "now_playing", 0.0)
    assert snap["music_color/state"] == "#FF3333" and '"rgb": [255, 51, 51]' in snap["music_color/attributes"]
    st.playback.is_playing = False
    assert snapshot(store, st, "now_playing", 0.0)["music_color/state"] == ""
    assert light_color((128, 128, 128)) == (255, 255, 255)  # grey cover: white light
    assert handle_command("idle/set", "Ambient", store, st) and store.current.idle.mode == "ambient"
