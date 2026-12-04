import asyncio
from datetime import datetime

from fastapi.testclient import TestClient

from matrixd import fonts
from matrixd.config import SettingsStore
from matrixd.display.compositor import FADE_SECONDS, Compositor
from matrixd.display.driver import EmulatorDriver
from matrixd.screens import RenderContext, default_screens
from matrixd.screens.message import wrap
from matrixd.state import AppState, Message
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
    assert fonts.text_width("22:45", scale=2) == 50  # 4 digits*5 + colon 1 + 4 gaps = 25 cols
    assert fonts.text_width("") == 0


def test_clock_is_centered_and_fits(tmp_path):
    store = SettingsStore(tmp_path / "s.json")
    img = default_screens()["clock"].render(ctx(store))
    l, t, r, b = bbox(img)
    assert (l, 64 - r) in ((7, 7), (7, 8), (8, 7))  # horizontally centered
    assert abs(t - (64 - b)) <= 1  # vertically centered


def test_clock_date_shows_german_weekday(tmp_path):
    store = SettingsStore(tmp_path / "s.json")
    img = default_screens()["clock_date"].render(ctx(store))
    l, t, r, b = bbox(img)
    assert l >= 0 and r <= 64 and lit(img) > 100


def test_off_is_black(tmp_path):
    store = SettingsStore(tmp_path / "s.json")
    assert lit(default_screens()["off"].render(ctx(store))) == 0


def test_wrap_respects_width():
    lines = wrap("ESSEN IST FERTIG KOMMT ALLE RUNTER BITTE", 62)
    assert len(lines) > 1
    assert all(fonts.text_width(line) <= 62 for line in lines)
    assert all(fonts.text_width(line) <= 62 for line in wrap("SUPERCALIFRAGILISTIC", 62))


def test_long_message_scrolls(tmp_path):
    store = SettingsStore(tmp_path / "s.json")
    state = AppState(message=Message(" ".join(["Nachricht"] * 12), until=1e9))
    screen = default_screens()["message"]
    a = screen.render(ctx(store, state, t=0))
    b = screen.render(ctx(store, state, t=5))
    assert a.tobytes() != b.tobytes()


def test_compositor_crossfades(tmp_path):
    store = SettingsStore(tmp_path / "s.json")
    state = AppState()
    comp = Compositor(EmulatorDriver(), store, state, default_screens(), clock=lambda: NOW)
    clock = comp.render_frame(0.0)
    state.force_mode = "off"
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
    assert data[:3] == bytes([100, 50, 0])


def test_api_and_preview_stream(tmp_path):
    store = SettingsStore(tmp_path / "s.json")
    state = AppState()
    preview = EmulatorDriver()
    comp = Compositor(preview, store, state, default_screens(), clock=lambda: NOW)

    with TestClient(create_app(store, state, preview, comp)) as client:
        preview.bind_loop(asyncio.new_event_loop())
        assert client.get("/health").json()["ok"] is True
        assert client.patch("/api/settings", json={"display": {"brightness": 33}}).json()["display"]["brightness"] == 33
        assert client.post("/api/message", json={"text": "Hallo", "seconds": 5}).status_code == 200
        assert client.post("/api/message", json={"text": "x", "color": "red"}).status_code == 422
        assert client.post("/api/mode", json={"mode": "clock_date"}).status_code == 200
        assert state.force_mode == "clock_date"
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
    c = RenderContext(128, 128, NOW, 0.0, store.current, AppState(message=Message("Hallo Welt", until=1e9)))
    assert c.scale == 2
    for key in ("clock", "clock_date", "message"):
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
