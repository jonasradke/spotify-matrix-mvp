import asyncio
from datetime import datetime

from fastapi.testclient import TestClient

from matrixd import fonts
from matrixd.config import SettingsStore
from matrixd.display.compositor import FADE_SECONDS, Compositor
from matrixd.display.driver import EmulatorDriver
from matrixd.screens import RenderContext, default_screens
from matrixd.screens.text import wrap
from matrixd.state import AppState
from matrixd.web.server import create_app

NOW = datetime(2026, 12, 3, 22, 45)  # a Thursday


def pixels(img):
    b = img.convert("RGB").tobytes()
    return [tuple(b[i:i + 3]) for i in range(0, len(b), 3)]


def lit(img):
    return sum(1 for p in pixels(img) if p != (0, 0, 0))


def bbox(img):
    return img.getbbox()


def ctx(store, state=None, t=0.0):
    return RenderContext(64, 64, NOW, t, store.current, state or AppState())


def test_font_widths():
    assert fonts.text_width("") == 0
    # tabular digits: every time of day has the same width, so the clock never jitters
    assert len({fonts.text_width(f"{h:02d}:{m:02d}", scale=2) for h in range(24) for m in range(60)}) == 1
    assert fonts.text_width("il") < fonts.text_width("WM")  # letters are proportional
    f = fonts.get(1)
    assert f.resolve("ő") == "o" and f.resolve("中") == "?"  # unknown letters degrade gracefully


def test_fit_picks_largest_that_fits():
    f = fonts.fit("88:88", 60, 32)
    assert fonts.text_width("88:88", font=f) <= 60 and f.cap <= 32
    assert fonts.fit("88:88", 124, 64, spacing=4).name == "modern/32x64"


def test_clock_is_centered_and_fits(tmp_path):
    store = SettingsStore(tmp_path / "s.json")
    img = default_screens()["clock"].render(ctx(store))
    l, t, r, b = bbox(img)
    assert abs(l - (64 - r)) <= 1 and l >= 2  # horizontally centered, not touching the edge
    assert abs(t - (64 - b)) <= 1  # vertically centered


def test_info_without_data_is_clock_and_date(tmp_path):
    store = SettingsStore(tmp_path / "s.json")
    img = default_screens()["clock_info"].render(ctx(store))
    l, t, r, b = bbox(img)
    assert l >= 0 and r <= 64 and lit(img) > 100


def test_info_shows_weather_and_room(tmp_path):
    from matrixd.screens.info import InfoScreen

    store = SettingsStore(tmp_path / "s.json")
    for size in (64, 128):
        st = AppState()
        bare = InfoScreen().render(RenderContext(size, size, NOW, 0.0, store.current, st))
        st.info.update({"weather": {"temp": -12.4, "condition": "lightning-rainy", "high": -10, "low": -15},
                        "room": {"temp": 21.3, "humidity": 45, "co2": 1700}}, 0.0)
        c = RenderContext(size, size, NOW, 0.0, store.current, st)
        scr = InfoScreen()
        assert len(scr.rows(c)) == 2 and scr.rows(c)[1][3] == "Lüften"  # high CO2: open the window
        img = scr.render(c)
        l, t, r, b = img.getbbox()
        assert l >= 0 and r <= size and t >= 0 and b <= size
        low = (0, size * 2 // 3, size, size)  # the info lines sit in the lower third
        assert lit(img.crop(low)) > lit(bare.crop(low))
        assert (255, 50, 40) in set(pixels(img))  # the red CO2 warning


def test_off_is_black(tmp_path):
    store = SettingsStore(tmp_path / "s.json")
    assert lit(default_screens()["off"].render(ctx(store))) == 0


def test_wrap_respects_width():
    lines = wrap("Essen ist fertig, kommt alle runter bitte", 62)
    assert len(lines) > 1
    assert all(fonts.text_width(line) <= 62 for line in lines)
    assert all(fonts.text_width(line) <= 62 for line in wrap("Supercalifragilisticexpialigetisch", 62))


def test_compositor_crossfades(tmp_path):
    store = SettingsStore(tmp_path / "s.json")
    state = AppState()
    comp = Compositor(EmulatorDriver(), store, state, default_screens(), clock=lambda: NOW)
    clock = comp.render_frame(0.0)
    state.switched_off = True
    start = comp.render_frame(0.1)  # fade starts here (still shows the clock)
    mid = comp.render_frame(0.1 + FADE_SECONDS / 2)
    end = comp.render_frame(0.1 + FADE_SECONDS + 0.01)
    assert comp.current_key == "off"
    assert start.tobytes() == clock.tobytes()
    assert 0 < max(p[1] for p in pixels(mid)) < max(p[1] for p in pixels(clock))
    assert lit(end) == 0


def test_emulator_applies_brightness():
    from PIL import Image

    drv = EmulatorDriver(2, 1)
    drv.show(Image.new("RGB", (2, 1), (200, 100, 0)), 50)
    _, data = drv.snapshot()
    assert data[:3] == bytes([151, 75, 0])  # perceptual: half brightness looks like 76 %


def test_api_and_preview_stream(tmp_path):
    store = SettingsStore(tmp_path / "s.json")
    state = AppState()
    preview = EmulatorDriver()
    comp = Compositor(preview, store, state, default_screens(), clock=lambda: NOW)

    with TestClient(create_app(store, state, preview, comp)) as client:
        preview.bind_loop(asyncio.new_event_loop())
        assert client.get("/health").json()["ok"] is True
        assert client.patch("/api/settings", json={"display": {"brightness": 33}}).json()["display"]["brightness"] == 33
        assert client.post("/api/message", json={"text": "Hallo"}).status_code in (404, 405)
        assert client.post("/api/power", json={"on": False}).status_code == 200
        assert state.switched_off and client.get("/api/state").json()["on"] is False
        assert client.post("/api/mode", json={"mode": "clock"}).status_code in (404, 405)
        assert '<div id="root">' in client.get("/").text

        preview.show(comp.render_frame(0.0), 100)
        with client.websocket_connect("/ws/preview") as ws:
            assert ws.receive_json() == {"width": 64, "height": 64}
            assert len(ws.receive_bytes()) == 64 * 64 * 3


def test_reverse_bands_swaps_output_halves():
    from PIL import Image

    from matrixd.display.driver import reverse_bands

    img = Image.new("RGB", (4, 4))
    img.paste((255, 0, 0), (0, 0, 4, 2))  # top half red
    out = reverse_bands(img, 2)
    assert out.getpixel((0, 3)) == (255, 0, 0) and out.getpixel((0, 0)) == (0, 0, 0)


def test_screens_scale_to_128(tmp_path):
    store = SettingsStore(tmp_path / "s.json")
    c = RenderContext(128, 128, NOW, 0.0, store.current, AppState())
    assert c.scale == 2
    for key in ("clock", "clock_info"):
        img = default_screens()[key].render(c)
        l, t, r, b = img.getbbox()
        assert l >= 0 and r <= 128 and t >= 0 and b <= 128
        assert r - l > 64, key  # actually uses the bigger panel


def test_default_matrix_matches_panel():
    from matrixd.config import MatrixSettings

    m = MatrixSettings()
    assert (m.width, m.height, m.hardware_mapping, m.parallel_reversed) == (128, 128, "regular", True)


def test_built_assets_are_served(tmp_path):
    """The React build must be complete: every file the pages link to is served."""
    import re

    from fastapi.testclient import TestClient

    from matrixd.config import SettingsStore
    from matrixd.display.driver import EmulatorDriver
    from matrixd.state import AppState
    from matrixd.web.server import create_app

    app = create_app(SettingsStore(tmp_path / "s.json"), AppState(), EmulatorDriver(64, 64))
    with TestClient(app) as c:
        for page in ("/", "/login"):
            html = c.get(page).text
            links = re.findall(r'(?:src|href)="(/assets/[^"]+)"', html)
            assert links, page
            for link in links:
                r = c.get(link)
                assert r.status_code == 200, link
                assert "immutable" in r.headers["cache-control"]
        assert c.get("/assets/..%2Findex.html").status_code == 404
        for f in ("/icon.svg", "/icon-192.png", "/icon-512.png", "/manifest.webmanifest", "/sw.js"):
            assert c.get(f).status_code == 200, f
        assert c.get("/sw.js").headers["cache-control"] == "no-cache"


def test_hello_and_test_pattern_replace_each_other(tmp_path):
    from fastapi.testclient import TestClient

    from matrixd.config import SettingsStore
    from matrixd.state import AppState
    from matrixd.web.server import create_app

    state = AppState()
    app = create_app(SettingsStore(tmp_path / "s.json"), state, EmulatorDriver(64, 64))
    with TestClient(app) as c:
        c.post("/api/testpattern", json={"seconds": 60})
        assert c.get("/api/state").json()["test_left"] > 0
        c.post("/api/hello", json={"seconds": 20})
        s = c.get("/api/state").json()
        assert s["hello_left"] > 0 and s["test_left"] == 0
        c.post("/api/hello", json={"seconds": 0})
        assert c.get("/api/state").json()["hello_left"] == 0


def test_crossfade_eases_and_resets_after_a_gap():
    from PIL import Image

    from matrixd.screens.base import Crossfade, ease

    assert ease(0) == 0 and ease(1) == 1 and ease(0.5) == 0.5 and ease(0.1) < 0.1  # gentle start
    black, white = Image.new("RGB", (4, 4)), Image.new("RGB", (4, 4), (255, 255, 255))
    f = Crossfade(1.0)
    f.apply("a", black, 0.0)
    assert f.apply("b", white, 0.1).getpixel((0, 0))[0] == 0  # the change starts from what was shown
    mid = f.apply("b", white, 0.6).getpixel((0, 0))[0]
    assert 100 < mid < 155 and f.apply("b", white, 1.1).getpixel((0, 0))[0] == 255
    g = Crossfade(1.0)
    g.apply("a", black, 0.0)
    assert g.apply("b", white, 60.0).getpixel((0, 0))[0] == 255  # not shown for a minute: no stale fade


def test_brightness_glides(tmp_path):
    from matrixd.display.compositor import Compositor
    from matrixd.display.driver import EmulatorDriver

    store = SettingsStore(tmp_path / "s.json")
    store.update({"display": {"brightness": 80}})
    comp = Compositor(EmulatorDriver(64, 64), store, AppState(), default_screens())
    assert comp.brightness_at(0.0) == 80
    store.update({"display": {"brightness": 20}})
    mid = comp.brightness_at(0.25)
    assert 20 < mid < 80
    assert comp.brightness_at(2.0) == 20


def test_font_setting_and_samples(tmp_path):
    store = SettingsStore(tmp_path / "s.json")
    assert store.current.display.font == "modern"
    assert store.update({"display": {"font": "terminal_bold"}}).display.font == "terminal_bold"
    assert store.update({"display": {"font": "comic-sans"}}).display.font == "modern"  # unknown: default
    for fam in fonts.FAMILIES:
        fonts.use(fam)
        img = default_screens()["clock"].render(ctx(store))
        l, t, r, b = bbox(img)
        assert l >= 1 and r <= 63, fam
    fonts.use("modern")


def test_dither_setting(tmp_path):
    store = SettingsStore(tmp_path / "s.json")
    assert store.current.matrix.pwm_dither_bits == 1  # measured: ~doubles the refresh rate
    assert store.update({"matrix": {"pwm_dither_bits": 7}}).matrix.pwm_dither_bits == 2  # clamped


def test_frame_rate_follows_motion(tmp_path):
    from matrixd.display.compositor import Compositor
    from matrixd.display.driver import EmulatorDriver
    from matrixd.screens.base import IDLE_FPS, MOTION_FPS

    store = SettingsStore(tmp_path / "s.json")
    st = AppState()
    comp = Compositor(EmulatorDriver(64, 64), store, st, default_screens(), clock=lambda: NOW)
    comp.brightness_at(0.0)
    comp.render_frame(0.0)
    comp.render_frame(1.0)
    assert comp.wanted_fps == IDLE_FPS  # static clock: no need for 30 fps
    st.switched_off = True
    comp.render_frame(1.1)
    assert comp.wanted_fps == MOTION_FPS  # crossfading to the new screen
    comp.render_frame(3.0)
    assert comp.wanted_fps == IDLE_FPS


def test_progress_bar_moves_in_steps():
    from PIL import Image

    from matrixd.screens.now_playing import PROGRESS_STEPS, NowPlayingScreen

    shades = set()
    for i in range(200):
        img = Image.new("RGB", (64, 64))
        NowPlayingScreen._draw_progress(img, 0.5 + i / 200 / 64, (255, 255, 255))
        shades.add(img.getpixel((32, 63)))
    assert len(shades) <= PROGRESS_STEPS + 1  # a few panel updates per pixel, not one per frame


def test_panel_gains_setting(tmp_path):
    store = SettingsStore(tmp_path / "s.json")
    assert store.current.display.panel_gains == []
    s = store.update({"display": {"panel_gains": [[100, 90, 300], "x", [100, 100, 100]]}})
    assert s.display.panel_gains == [[100, 90, 100]]  # clamped; junk counts as neutral; neutral tail dropped
    s = store.update({"display": {"panel_gains": ["x", [80, 80, 80]]}})
    assert s.display.panel_gains == [[100, 100, 100], [80, 80, 80]]
    assert store.update({"display": {"panel_gains": [[10, 50, 50]]}}).display.panel_gains == [[40, 50, 50]]


def test_panel_gains_scale_only_their_panel():
    from PIL import Image

    from matrixd.display.driver import PanelGains

    g = PanelGains(64, 64)
    frame = Image.new("RGB", (128, 128), (200, 200, 200))
    assert g.apply(frame) is frame  # no correction: untouched
    g.set([[100, 100, 100], [50, 100, 75]])
    out = g.apply(frame)
    assert out.getpixel((10, 10)) == (200, 200, 200)  # panel 1 (top left)
    assert out.getpixel((70, 10)) == (100, 200, 150)  # panel 2 (top right)
    assert out.getpixel((70, 70)) == (200, 200, 200)  # panel 4 untouched
    assert frame.getpixel((70, 10)) == (200, 200, 200)  # the preview's frame is not changed


def test_white_balance_follows_brightness(tmp_path):
    from PIL import Image

    from matrixd.display.driver import PanelGains, white_at

    dim, bright = [100, 80, 90], [90, 100, 90]
    assert white_at(5, dim, bright) == (100, 80, 90)  # dim and below: the dim white
    assert white_at(100, dim, bright) == (90, 100, 90)
    assert white_at(32, dim, bright) == (95, 90, 90)  # halfway on a log scale (10 -> 100)
    g = PanelGains(64, 64)
    g.set([[100, 100, 100], [50, 100, 100]])
    g.set_white((90, 100, 80))
    out = g.apply(Image.new("RGB", (128, 128), (200, 200, 200)))
    assert out.getpixel((10, 10)) == (180, 200, 160)  # the white for every panel
    assert out.getpixel((70, 10)) == (90, 200, 160)  # times the panel's own gains
    store = SettingsStore(tmp_path / "s.json")
    s = store.update({"display": {"white_dim": [100, 300, "x"], "white_bright": "junk"}})
    assert s.display.white_dim == [100, 100, 88] and s.display.white_bright == [90, 100, 90]


def test_calibrate_screen(tmp_path):
    from matrixd.scheduler import choose_screen

    store = SettingsStore(tmp_path / "s.json")
    st = AppState(calibrate_until=10.0, calibrate_level=100, calibrate_panel=1)
    assert choose_screen(store.current, st, NOW, 5.0) == "calibrate"
    img = default_screens()["calibrate"].render(RenderContext(128, 128, NOW, 5.0, store.current, st))
    assert img.getpixel((10, 10)) == (100, 100, 100)
    assert img.getpixel((127, 127)) == (100, 100, 100)
    assert (0, 0, 0) in {img.getpixel((x, y)) for x in range(64, 80) for y in range(0, 12)}  # "2" in panel 2


def test_refresh_limit_from_measurement(tmp_path):
    from matrixd.config import MatrixSettings
    from matrixd.display import refresh

    out = "\b\b\b\b 219.0Hz (lowest: 150.0Hz)" * 1 + "".join(f"\b\b{200 + i % 40:6.1f}Hz" for i in range(500))
    samples = refresh.parse(out)
    assert 150.0 not in samples and len(samples) == 501
    limit, info = refresh.limit_for([150.0] * 50 + [200 + i % 40 for i in range(500)])  # slow start ignored
    assert limit == int(200 * refresh.HEADROOM) and info["lowest_hz"] == 200
    assert refresh.limit_for([200.0] * 10)[0] == 0  # too few samples: no cap
    assert refresh.limit_for([50.0] * 100)[0] == 0  # too slow to trust

    calls = []

    def fake(cfg):
        calls.append(cfg)
        return [210.0] * 200

    cfg = MatrixSettings()
    assert refresh.auto_limit(cfg, "Raspberry Pi 4", tmp_path, measure=fake)[0] == 199
    assert refresh.auto_limit(cfg, "Raspberry Pi 4", tmp_path, measure=fake)[0] == 199
    assert len(calls) == 1  # cached
    refresh.auto_limit(MatrixSettings(pwm_bits=9), "Raspberry Pi 4", tmp_path, measure=fake)
    assert len(calls) == 2  # panel settings changed: measured again

    def broken(cfg):
        raise RuntimeError("no panel")

    assert refresh.auto_limit(MatrixSettings(pwm_bits=8), None, tmp_path, measure=broken)[0] == 0
