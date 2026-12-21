from datetime import datetime, timezone

from matrixd.brightness import PAUSE_S, AutoBrightness, clear_sky_lux, compute, curve, sun_elevation
from matrixd.config import SettingsStore
from matrixd.mqtt import handle_command, snapshot
from matrixd.state import AppState


def make(tmp_path, **display):
    store = SettingsStore(tmp_path / "s.json")
    store.update({"display": {"auto_brightness": True, **display},
                  "system": {"latitude": 52.5, "longitude": 13.4}})
    return store, AppState()


def test_sun_elevation_berlin():
    noon = datetime(2026, 6, 21, 11, 8, tzinfo=timezone.utc)  # solar noon in Berlin
    assert 60 < sun_elevation(52.5, 13.4, noon) < 62
    midnight = datetime(2026, 6, 21, 23, 0, tzinfo=timezone.utc)
    assert sun_elevation(52.5, 13.4, midnight) < -10
    winter_noon = datetime(2026, 12, 21, 11, 5, tzinfo=timezone.utc)
    assert 13 < sun_elevation(52.5, 13.4, winter_noon) < 15


def test_curve_and_daylight():
    assert curve(0) == 8
    assert 35 < curve(99) < 37
    assert curve(9) < 16  # a dim room
    assert curve(1e6) == 100
    assert clear_sky_lux(-10) == 0
    assert clear_sky_lux(30) > clear_sky_lux(5) > clear_sky_lux(-3) > 0


def test_without_home_assistant_follows_the_sun(tmp_path):
    store, state = make(tmp_path)
    day = compute(store.current, state, datetime(2026, 6, 21, 11, 0, tzinfo=timezone.utc), 0.0)
    night = compute(store.current, state, datetime(2026, 6, 21, 23, 0, tzinfo=timezone.utc), 0.0)
    assert day.source == night.source == "sun"
    assert night.target == 8  # auto_min
    assert day.target > 40
    # clouds dim the daylight
    state.info.update({"weather": {"condition": "pouring"}}, 0.0)
    rainy = compute(store.current, state, datetime(2026, 6, 21, 11, 0, tzinfo=timezone.utc), 0.0)
    assert rainy.target < day.target


def test_home_assistant_light_data_wins(tmp_path):
    store, state = make(tmp_path)
    noon = datetime(2026, 6, 21, 11, 0, tzinfo=timezone.utc)
    state.info.update({"light": {"lux": 0, "room": 0}}, 0.0)  # blinds shut, lights off
    r = compute(store.current, state, noon, 1.0)
    assert (r.source, r.target) == ("ha", 8)
    state.info.update({"light": {"lux": 0, "room": 1}}, 0.0)  # room lights fully on
    assert compute(store.current, state, noon, 1.0).target == 70
    # stale light data: back to the sun
    assert compute(store.current, state, noon, 3600.0).source == "sun"


def test_limits(tmp_path):
    store, state = make(tmp_path, auto_min=20, auto_max=30)
    state.info.update({"light": {"lux": 100000}}, 0.0)
    assert compute(store.current, state, datetime.now(timezone.utc), 0.0).target == 30
    store.update({"display": {"auto_min": 50, "auto_max": 10}})  # max never below min
    assert store.current.display.auto_max == 50


def test_manual_change_pauses_an_hour(tmp_path):
    store, state = make(tmp_path)
    wall = [1000.0]
    auto = AutoBrightness(store, state, clock=lambda: datetime(2026, 6, 21, 23, tzinfo=timezone.utc),
                          wall=lambda: wall[0])
    assert auto.target(0.0) == 8
    store.update({"display": {"brightness": 90}})
    assert auto.target(10.0) == 90 and not auto.active
    wall[0] += PAUSE_S + 1
    assert 8 < auto.target(20.0) < 90  # back to automatic, which has learned to be brighter here
    store.update({"display": {"brightness": 40}})
    assert auto.target(25.0) == 40 and not auto.active
    auto.resume()  # hands it back at once
    assert auto.active and auto.target(30.0) != 40
    store.update({"display": {"auto_brightness": False}})
    assert auto.target(40.0) == 40


def test_mqtt_switch_and_reported_brightness(tmp_path):
    store, state = make(tmp_path)
    assert handle_command("auto_brightness/set", "OFF", store, state)
    assert not store.current.display.auto_brightness
    snap = snapshot(store, state, "clock", 0.0, brightness=12)
    assert snap["auto_brightness/state"] == "OFF"
    assert '"brightness": 12' in snap["light/state"]
    assert handle_command("info/set", '{"light": {"lux": 250, "room": 0.4}}', store, state, now=lambda: 5.0)
    assert state.info.fresh("light", 5.0) == {"lux": 250.0, "room": 0.4}


def test_place_is_validated(tmp_path):
    store = SettingsStore(tmp_path / "s.json")
    store.update({"system": {"latitude": "95", "longitude": "abc"}})
    assert store.current.system.latitude is None and store.current.system.longitude is None
    store.update({"system": {"latitude": 52.52437, "longitude": -13.41}})
    assert (store.current.system.latitude, store.current.system.longitude) == (52.524, -13.41)


def _auto(tmp_path, when, wall):
    from matrixd.brightness import Learned
    store, state = make(tmp_path)
    auto = AutoBrightness(store, state, clock=lambda: when, wall=lambda: wall[0],
                          learned=Learned(tmp_path / "learned.json"))
    return store, state, auto


def test_learns_from_a_manual_change_once_the_slider_rests(tmp_path):
    from matrixd.brightness import Learned
    evening = datetime(2026, 12, 21, 21, 0, tzinfo=timezone.utc)  # dark: the sun says auto_min
    wall = [1000.0]
    store, state, auto = _auto(tmp_path, evening, wall)
    assert auto.target(0.0) == 8
    for v in (20, 30, 40):  # a slider drag
        store.update({"display": {"brightness": v}})
    assert auto.target(1.0) == 40  # paused, shows the hand value
    wall[0] += 30  # the slider has rested: learned
    auto.target(2.0)
    auto.resume()
    learned = auto.target(10.0)
    assert 25 < learned < 40  # most of the way there after one change
    # it is kept across a restart, and only for this hour of the dark, not by day
    again = Learned(tmp_path / "learned.json")
    assert again.offsets == auto.learned.offsets and len(again.offsets) == 1
    assert next(iter(again.offsets)).startswith("hour:")
    midday = datetime(2026, 6, 21, 11, 0, tzinfo=timezone.utc)
    assert compute(store.current, state, midday, 0.0, again).target == compute(store.current, state, midday, 0.0).target
    auto.forget()
    assert auto.target(20.0) == 8


def test_learns_by_light_level_with_a_sensor(tmp_path):
    from matrixd.brightness import Learned
    noon = datetime(2026, 6, 21, 11, 0, tzinfo=timezone.utc)
    store, state = make(tmp_path)
    learned = Learned()
    state.info.update({"light": {"lux": 100, "room": 0}}, 0.0)
    r = compute(store.current, state, noon, 1.0, learned)
    learned.learn(r, 60)
    learned.learn(compute(store.current, state, noon, 1.0, learned), 60)
    assert 55 <= compute(store.current, state, noon, 1.0, learned).target <= 60
    state.info.update({"light": {"lux": 10000, "room": 0}}, 0.0)  # far brighter light: untouched
    assert compute(store.current, state, noon, 1.0, learned).target == compute(store.current, state, noon, 1.0).target


def test_no_learning_while_already_paused_or_when_switched_off(tmp_path):
    evening = datetime(2026, 12, 21, 21, 0, tzinfo=timezone.utc)
    wall = [1000.0]
    store, state, auto = _auto(tmp_path, evening, wall)
    auto.target(0.0)
    store.update({"display": {"auto_brightness": False}})
    store.update({"display": {"brightness": 90}})
    wall[0] += 60
    auto.target(1.0)
    assert auto.learned.offsets == {}
