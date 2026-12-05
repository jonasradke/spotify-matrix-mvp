import json

from matrixd.config import Settings, SettingsStore


def test_defaults_roundtrip():
    s = Settings()
    assert Settings.from_dict(s.to_dict()) == s


def test_invalid_values_fall_back_or_clamp():
    s = Settings.from_dict({
        "display": {"brightness": 500, "progress_color": "green", "show_progress": "off"},
        "idle": {"mode": "disco", "quiet_start": "25:00", "quiet_end": "07:30", "color": "#abcdef"},
        "matrix": {"gpio_slowdown": -3, "rows": "abc"},
    })
    assert s.display.brightness == 100
    assert s.display.progress_color == "#1ED760"
    assert s.display.show_progress is False
    assert s.idle.mode == "clock"
    assert s.idle.quiet_start == "00:00"
    assert s.idle.quiet_end == "07:30"
    assert s.idle.color == "#ABCDEF"
    assert s.matrix.gpio_slowdown == 0
    assert s.matrix.rows == 64


def test_garbage_input_gives_defaults():
    assert Settings.from_dict(None) == Settings()
    assert Settings.from_dict({"display": "nope"}) == Settings()


def test_merged_partial_patch_keeps_other_values():
    s = Settings().merged({"display": {"brightness": 20}, "unknown": {"x": 1}})
    assert s.display.brightness == 20
    assert s.display.show_progress == Settings().display.show_progress


def test_store_persists_and_notifies(tmp_path):
    path = tmp_path / "settings.json"
    store = SettingsStore(path)
    seen = []
    store.on_change(lambda old, new: seen.append((old.idle.mode, new.idle.mode)))
    store.update({"idle": {"mode": "clock_info"}})
    assert json.loads(path.read_text())["idle"]["mode"] == "clock_info"
    assert SettingsStore(path).current.idle.mode == "clock_info"
    assert seen == [("clock", "clock_info")]

    assert not list(tmp_path.glob(".settings-*"))  # no temp files left behind


def test_corrupt_file_is_set_aside(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text("{not json")
    store = SettingsStore(path)
    assert store.current == Settings()
    assert (tmp_path / "settings.corrupt.json").exists()

def test_old_clock_date_becomes_clock_info():
    assert Settings.from_dict({"idle": {"mode": "clock_date"}}).idle.mode == "clock_info"
