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
    assert len(ids) == len(set(ids)) == 11
    assert all(c["device"]["identifiers"] == ["matrixd_matrix"] for c in d.values())
    assert d["homeassistant/select/matrix/mode/config"]["options"] == ["Automatisch", "Uhr", "Uhr + Datum", "Aus"]
    json.dumps(d)  # serialisable
    assert MqttConfig.node_from_hostname("Matrix-Zero") == "matrix_zero"


def test_light_commands(tmp_path):
    store, state = setup(tmp_path)
    assert handle_command("light/set", '{"state": "OFF"}', store, state)
    assert state.force_mode == "off"
    assert json.loads(snapshot(store, state, "off", 0)["light/state"])["state"] == "OFF"
    assert handle_command("light/set", '{"state": "ON", "brightness": 40}', store, state)
    assert state.force_mode is None and store.current.display.brightness == 40
    state.force_mode = "clock"  # ON must not override a chosen mode
    handle_command("light/set", '{"state": "ON"}', store, state)
    assert state.force_mode == "clock"
    assert not handle_command("light/set", '{"state": "ON", "brightness": "viel"}', store, state)


def test_select_and_switch(tmp_path):
    store, state = setup(tmp_path)
    assert handle_command("mode/set", "Uhr + Datum", store, state) and state.force_mode == "clock_date"
    assert snapshot(store, state, None, 0)["mode/state"] == "Uhr + Datum"
    assert not handle_command("mode/set", "Disco", store, state)
    assert handle_command("idle/set", "Aus", store, state) and store.current.idle.mode == "off"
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
