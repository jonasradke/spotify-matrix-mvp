import json

from matrixd.config import SettingsStore
from matrixd.mqtt import MqttConfig, discovery, handle_command, retired_topics, snapshot
from matrixd.state import AppState, Playback


def setup(tmp_path):
    return SettingsStore(tmp_path / "s.json"), AppState()


def test_discovery_payloads():
    cfg = MqttConfig("broker", node_id="matrix")
    d = discovery(cfg)
    light = d["homeassistant/light/matrix/light/config"]
    assert light["schema"] == "json" and light["command_topic"] == "matrixd/matrix/light/set"
    assert light["availability_topic"] == "matrixd/matrix/status"
    ids = [c["unique_id"] for c in d.values()]
    assert len(ids) == len(set(ids)) == 15
    assert all(c["device"]["identifiers"] == ["matrixd_matrix"] for c in d.values())
    assert "homeassistant/select/matrix/mode/config" not in d  # one on/off and one idle choice
    assert "homeassistant/select/matrix/mode/config" in retired_topics(MqttConfig("h"))
    assert d["homeassistant/select/matrix/idle/config"]["options"] == ["Uhr", "Uhr + Info", "Ambient", "Haustier", "Abwechselnd", "Dunkel"]
    json.dumps(d)  # serialisable
    assert MqttConfig.node_from_hostname("Matrix-Zero") == "matrix_zero"


def test_light_commands(tmp_path):
    store, state = setup(tmp_path)
    assert handle_command("light/set", '{"state": "OFF"}', store, state)
    assert state.switched_off
    assert json.loads(snapshot(store, state, "off", 0)["light/state"])["state"] == "OFF"
    assert handle_command("light/set", '{"state": "ON", "brightness": 40}', store, state)
    assert not state.switched_off and store.current.display.brightness == 40
    assert not handle_command("light/set", '{"state": "ON", "brightness": "viel"}', store, state)


def test_select_and_switch(tmp_path):
    store, state = setup(tmp_path)
    assert not handle_command("mode/set", "Uhr", store, state)  # the mode select is gone
    assert handle_command("idle/set", "Uhr + Info", store, state) and store.current.idle.mode == "clock_info"
    assert snapshot(store, state, None, 0)["idle/state"] == "Uhr + Info"
    assert handle_command("idle/set", "Dunkel", store, state) and store.current.idle.mode == "off"
    assert handle_command("progress/set", "OFF", store, state) and not store.current.display.show_progress


def test_messages_are_gone(tmp_path):
    store, state = setup(tmp_path)
    assert not handle_command("text/set", "Hallo", store, state)
    assert not handle_command("message/set", '{"text": "Essen!"}', store, state)
    assert not handle_command("unknown/set", "1", store, state)
    cfg = MqttConfig(host="h", node_id="matrix")
    assert "homeassistant/text/matrix/message/config" in retired_topics(cfg)
    assert not any("/text/" in topic for topic in discovery(cfg))


def test_snapshot_playback(tmp_path):
    store, state = setup(tmp_path)
    s = snapshot(store, state, None, 0)
    assert s["track/state"] == "" and s["playing/state"] == "OFF" and s["screen/state"] == "unbekannt"
    state.playback = Playback(track="Song", artist="Band", album="LP", art_url="small", art_url_large="big", is_playing=True)
    state.spotify_status = "ok"
    s = snapshot(store, state, "now_playing", 0)
    assert (s["track/state"], s["artist/state"], s["cover/url"], s["playing/state"]) == ("Song", "Band", "big", "ON")
    assert s["screen/state"] == "Musik" and s["spotify/state"] == "Verbunden"


def test_info_from_home_assistant(tmp_path):
    store, state = setup(tmp_path)
    payload = json.dumps({"weather": {"temp": "3.4", "condition": "rainy", "high": 6, "low": None, "x": 1},
                          "room": {"temp": 21.26, "humidity": 44, "co2": "unavailable"}})
    assert handle_command("info/set", payload, store, state, now=lambda: 100.0)
    assert state.info.fresh("weather", 100.0) == {"temp": 3.4, "condition": "rainy", "high": 6.0}
    assert state.info.fresh("room", 100.0) == {"temp": 21.26, "humidity": 44.0}
    assert state.info.fresh("room", 100.0 + 31 * 60) == {}  # stale room data is not shown
    assert handle_command("info/set", '{"room": {}}', store, state, now=lambda: 200.0)
    assert state.info.fresh("room", 200.0) == {} and state.info.fresh("weather", 200.0)  # parts are separate
    assert not handle_command("info/set", "kaputt", store, state)
