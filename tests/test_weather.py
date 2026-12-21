import asyncio

import httpx

from matrixd.config import SettingsStore
from matrixd.sources.weather import WeatherSource, condition, parse
from matrixd.state import AppState

DATA = {"current": {"temperature_2m": 4.2, "weather_code": 61, "is_day": 1},
        "daily": {"temperature_2m_max": [6.0], "temperature_2m_min": [1.5]}}


def test_parse_and_conditions():
    assert parse(DATA) == {"temp": 4.2, "condition": "rainy", "night": False, "high": 6.0, "low": 1.5}
    assert condition(0, True) == "sunny" and condition(0, False) == "clear-night"
    assert condition(1234, True) == "cloudy"


def make(tmp_path, place=True):
    store = SettingsStore(tmp_path / "s.json")
    if place:
        store.update({"system": {"latitude": 52.5, "longitude": 13.4}})
    calls = []

    def handler(request):
        calls.append(request.url.params["latitude"])
        return httpx.Response(200, json=DATA)

    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    t = [1000.0]
    return WeatherSource(store, AppState(), http, clock=lambda: t[0]), calls, t


def test_fetches_without_home_assistant(tmp_path):
    src, calls, _ = make(tmp_path)
    asyncio.run(src.fetch())
    assert calls == ["52.50"] and src.state.info.fresh("weather", 1000.0)["condition"] == "rainy"


def test_steps_back_when_home_assistant_sends(tmp_path):
    src, calls, t = make(tmp_path)
    src.state.info.update({"weather": {"temp": 9, "condition": "sunny"}}, 990.0)  # from HA
    asyncio.run(src.fetch())
    assert calls == [] and src.state.info.weather["condition"] == "sunny"
    t[0] = 990.0 + 31 * 60  # HA went quiet: fetch again
    asyncio.run(src.fetch())
    assert calls == ["52.50"]


def test_needs_a_place(tmp_path):
    src, calls, _ = make(tmp_path, place=False)
    asyncio.run(src.fetch())
    assert calls == [] and src.state.info.weather == {}


def test_place_name_is_kept_and_cleaned(tmp_path):
    store = SettingsStore(tmp_path / "s.json")
    store.update({"system": {"latitude": 53.55, "longitude": 9.99, "place": "  Hamburg,\n Deutschland " + "x" * 100}})
    s = store.current.system
    assert s.place.startswith("Hamburg, Deutschland") and len(s.place) <= 80
    store.update({"system": {"place": 5}})
    assert store.current.system.place == ""


def test_place_search(tmp_path, monkeypatch):
    import matrixd.web.server as server
    from test_auth import make_client

    real = httpx.AsyncClient

    def fake(*a, **kw):
        def handler(request):
            assert request.url.params["name"] == "Hamburg"
            return httpx.Response(200, json={"results": [
                {"name": "Hamburg", "admin1": "Hamburg", "country": "Deutschland", "latitude": 53.5507, "longitude": 9.993},
                {"name": "broken"}]})
        return real(transport=httpx.MockTransport(handler))

    monkeypatch.setattr(server.httpx, "AsyncClient", fake)
    client = make_client(tmp_path, None)
    r = client.get("/api/places", params={"q": " Hamburg "})
    assert r.json() == [{"name": "Hamburg", "where": "Deutschland", "latitude": 53.551, "longitude": 9.993}]
    assert client.get("/api/places", params={"q": "H"}).json() == []
