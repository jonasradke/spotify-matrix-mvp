"""Clock faces, ambient styles, pet, countdowns, listening stats, the mix and the games."""

import random
from datetime import date, datetime

import pytest
from PIL import Image
from fastapi.testclient import TestClient

from matrixd import fonts
from matrixd.config import AMBIENT_STYLES, CLOCK_STYLES, Settings, SettingsStore
from matrixd.countdown import upcoming
from matrixd.display.driver import EmulatorDriver
from matrixd.games import Arcade, Snake, Tetris
from matrixd.keep import Keep
from matrixd.pet import HUNGRY_AFTER_S, Pet
from matrixd.scheduler import choose_screen
from matrixd.screens import RenderContext, default_screens
from matrixd.screens.clocks import words_for
from matrixd.state import AppState, Playback
from matrixd.stats import ListeningStats
from matrixd.web.server import create_app

NOW = datetime(2026, 12, 6, 14, 37, 20)


def _frames(screen, settings, state=None, size=64, n=8, now=NOW):
    state = state or AppState()
    img = None
    for i in range(n):
        img = screen.render(RenderContext(size, size, now, 100 + i / 10, settings, state))
        assert img.size == (size, size)
    return img


def _lit(img) -> int:
    b = img.convert("RGB").tobytes()
    return sum(1 for i in range(0, len(b), 3) if b[i] + b[i + 1] + b[i + 2] > 60)


@pytest.mark.parametrize("style", CLOCK_STYLES)
@pytest.mark.parametrize("size", (64, 128))
def test_clock_faces_render(style, size):
    fonts.use("modern")
    s = Settings.from_dict({"idle": {"mode": "clock", "clock": style}})
    assert _lit(_frames(default_screens()["clock"], s, size=size)) > 20


@pytest.mark.parametrize("style", [a for a in AMBIENT_STYLES])
@pytest.mark.parametrize("size", (64, 128))
def test_ambient_styles_render(style, size):
    s = Settings.from_dict({"idle": {"mode": "ambient", "ambient": style}})
    img = _frames(default_screens()["ambient"], s, size=size, n=40)
    assert _lit(img) > 0


def test_word_clock_phrases():
    assert words_for(datetime(2026, 1, 1, 14, 37)) == "fünf nach halb drei"
    assert words_for(datetime(2026, 1, 1, 1, 2)) == "ein Uhr"
    assert words_for(datetime(2026, 1, 1, 23, 45)) == "viertel vor zwölf"
    assert words_for(datetime(2026, 1, 1, 12, 30)) == "halb eins"


def test_settings_validate_new_idle_values():
    i = Settings.from_dict({"idle": {"mode": "pet", "clock": "nope", "mix": ["pet", "x", "pet"], "mix_minutes": 0,
                                     "countdowns": [{"name": "A", "date": "2027-02-30x"},
                                                    {"name": " Urlaub ", "date": "2027-03-01", "icon": "plane"}],
                                     "pet_name": ""}}).idle
    assert (i.mode, i.clock, i.mix, i.mix_minutes, i.pet_name) == ("pet", "digits", ["pet"], 1, "Pixel")
    assert i.countdowns == [{"name": "Urlaub", "date": "2027-03-01", "icon": "plane", "yearly": False}]


def test_countdowns_upcoming_and_yearly():
    items = [{"name": "Gestern", "date": "2026-12-05", "icon": "star", "yearly": False},
             {"name": "Geburtstag", "date": "1990-12-05", "icon": "cake", "yearly": True},
             {"name": "Heute", "date": "2026-12-06", "icon": "party", "yearly": False},
             {"name": "Schalttag", "date": "2024-02-29", "icon": "star", "yearly": True}]
    got = upcoming(items, date(2026, 12, 6))
    assert [(c["name"], c["days"]) for c in got] == [("Heute", 0), ("Schalttag", 85), ("Geburtstag", 364)]


def test_pet_moods_and_feeding():
    wall = [1_000_000.0]
    mono = [0.0]
    pet = Pet(Keep(None), wall=lambda: wall[0], clock=lambda: mono[0])
    kw = dict(asleep_hours=(22.5, 7.0), weather={}, raining=False, music_ago=None)
    assert pet.mood(mono=0, hour=14, **kw) == "happy"
    assert pet.mood(mono=0, hour=23, **kw) == "sleep"
    assert pet.mood(mono=0, hour=3, **kw) == "sleep"
    assert pet.mood(mono=0, hour=14, **{**kw, "music_ago": 30}) == "dance"
    assert pet.mood(mono=0, hour=14, **{**kw, "weather": {"condition": "rainy"}}) == "rain"
    assert pet.mood(mono=0, hour=14, **{**kw, "weather": {"temp": -2}}) == "cold"
    wall[0] += HUNGRY_AFTER_S + 1
    assert pet.mood(mono=0, hour=14, **kw) == "hungry"
    pet.feed()
    assert pet.mood(mono=1, hour=14, **kw) == "eat"
    assert pet.mood(mono=10, hour=14, **kw) == "happy"
    assert pet.summary()["meals"] == 1


def test_pet_screen_renders_every_mood():
    st = AppState()
    st.pet = Pet(Keep(None))
    screen = default_screens()["pet"]
    s = Settings.from_dict({"idle": {"mode": "pet"}})
    for mood in ("happy", "sleep", "dance", "rain", "hungry", "cold", "hot", "eat", "love"):
        screen.mood = lambda ctx, m=mood: m
        st.pet.event = (mood, 100.0) if mood in ("eat", "love") else None
        _frames(screen, s, st, size=128, n=5)


def test_listening_stats_count_time_and_plays():
    t = [0.0]
    st = AppState()
    st.playback = Playback(track_id="a", track="Song", artist="Band, Gast", duration_ms=200000, is_playing=True)
    stats = ListeningStats(None, st, clock=lambda: t[0], today=lambda: NOW)
    for _ in range(40):  # 40 s of one song
        stats.tick()
        t[0] += 1
    s = stats.summary(NOW.date())
    assert s["plays"] == 1 and s["top_artist"] == "Band" and s["top_track"]["track"] == "Song"
    st.playback.is_playing = False
    for _ in range(100):
        stats.tick()
        t[0] += 1
    assert stats.summary(NOW.date())["minutes"] == 0  # 39 s so far
    assert len(stats.summary(NOW.date())["week"]) == 7


def test_mix_rotates_through_items():
    screens = default_screens()
    mix = screens["mix"]
    s = Settings.from_dict({"idle": {"mode": "mix", "mix": ["words", "pet", "countdown"], "mix_minutes": 1}})
    st = AppState()
    seen = set()
    for minute in range(4):
        now = NOW.replace(minute=minute)
        ctx = RenderContext(64, 64, now, 100 + minute * 60, s, st)
        seen.add(mix.current(ctx))
        mix.render(ctx)
    assert seen == {"words", "pet"}  # no countdown set: skipped


def test_snake_eats_grows_and_dies():
    g = Snake(random.Random(1))
    head = g.body[-1]
    g.fruit = (head[0] + 1, head[1])
    g.update(1 / g.speed + 0.001)
    assert g.score == 1 and len(g.body) == 4
    g.key("left")  # reversing is ignored
    g.update(1 / g.speed + 0.001)
    assert not g.over
    for _ in range(40):
        g.update(0.2)
    assert g.over  # ran into the wall


def test_tetris_clears_full_rows():
    g = Tetris(random.Random(2))
    for x in range(g.W - 4):
        g.board[g.H - 1][x] = "Z"
    g.piece, g.cells, g.pos = "I", [(0, 1), (1, 1), (2, 1), (3, 1)], (g.W - 4, 0)
    g.key("a")
    assert g.clearing == [g.H - 1] and g.score > 100
    g.update(0.5)
    assert g.lines == 1 and all(c is None for c in g.board[g.H - 1])


def test_arcade_high_score_and_timeout():
    t = [0.0]
    arcade = Arcade(Keep(None), clock=lambda: t[0], seed=3)
    assert arcade.start("snake") and arcade.playing(0)
    arcade.game.score = 7
    arcade.game.over = True
    arcade.quit()
    assert arcade.high["snake"] == 7
    arcade.start("tetris")
    t[0] = 200
    assert not arcade.playing(200) and arcade.game is None


def test_game_wins_over_music_and_switched_off():
    st = AppState()
    st.game = Arcade(Keep(None), clock=lambda: 0.0)
    st.game.start("tetris")
    st.switched_off = True
    st.playback = Playback(track_id="a", is_playing=True)
    assert choose_screen(Settings(), st, NOW, 1.0) == "game"
    st.game.quit()
    assert choose_screen(Settings(), st, NOW, 1.0) == "off"


def test_fun_api(tmp_path):
    store = SettingsStore(tmp_path / "s.json")
    st = AppState()
    st.pet = Pet(Keep(None))
    st.game = Arcade(Keep(None))
    st.stats = ListeningStats(None, st)
    client = TestClient(create_app(store, st, EmulatorDriver(64, 64)))
    fun = client.get("/api/state").json()["fun"]
    assert fun["pet"]["meals"] == 0 and fun["stats"]["minutes"] == 0 and fun["countdowns"] == []
    assert client.post("/api/pet/feed").json() == {"ok": True}
    assert client.get("/api/state").json()["fun"]["pet"]["meals"] == 1
    r = client.get("/api/looks/ambient/aurora.gif")
    assert r.status_code == 200 and r.content[:3] == b"GIF"
    assert client.get("/api/looks/ambient/nope.gif").status_code == 404
    with client.websocket_connect("/ws/game") as ws:
        ws.send_json({"start": "snake"})
        status = ws.receive_json()
        while status["game"] != "snake":
            status = ws.receive_json()
        ws.send_json({"quit": True})
        while status["game"] is not None:  # the game ended; close only after the last message
            status = ws.receive_json()


def test_toast_from_mqtt_shows_over_the_screen_and_goes(tmp_path):
    from matrixd.config import SettingsStore
    from matrixd.display.compositor import Compositor
    from matrixd.mqtt import handle_command

    st = AppState()
    store = SettingsStore(tmp_path / "s.json")
    st.switched_off = True  # shows even on a switched-off panel
    comp = Compositor(EmulatorDriver(64, 64), store, st, default_screens(), clock=lambda: NOW)
    assert not handle_command("toast/set", '{"text": ""}', store, st, now=lambda: 10.0)
    assert handle_command("toast/set", '{"text": "Groß", "icon": "rolladen_gross"}', store, st, now=lambda: 10.0)
    assert _lit(comp.render_frame(11.0)) > 40
    assert comp.wanted_fps > 10
    assert _lit(comp.render_frame(13.0)) == 0 and st.toast is None
    assert handle_command("toast/set", "Hallo", store, st, now=lambda: 20.0)
    assert st.toast.text == "Hallo" and st.toast.icon is None


@pytest.mark.parametrize("icon", ("rolladen_gross", "rolladen_klein", "rolladen_beide"))
def test_toast_blind_icons_render_at_both_sizes(icon):
    from matrixd.screens.toast import Toast, draw

    for size in (64, 128):
        ctx = RenderContext(size, size, NOW, 1.0, Settings(), AppState())
        img = draw(Image.new("RGB", (size, size)), ctx, Toast("Beide", icon, 0.0, 5.0))
        assert _lit(img) > 30
