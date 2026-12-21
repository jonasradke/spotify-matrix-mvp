import asyncio
import json
import os

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from matrixd.auth import COOKIE, Auth, LoginLimiter
from matrixd.config import SettingsStore
from matrixd.display.driver import EmulatorDriver
from matrixd.state import AppState
from matrixd.web.server import create_app, create_redirect_app

PW = "richtig-geheim"


@pytest.fixture
def auth(tmp_path):
    a = Auth(tmp_path / "auth.json")
    a.set_password(PW)
    return a


def make_client(tmp_path, auth, **kw):
    preview = EmulatorDriver()
    preview.bind_loop(asyncio.new_event_loop())
    app = create_app(SettingsStore(tmp_path / "s.json"), AppState(), preview, auth=auth, **kw)
    return TestClient(app, base_url="https://matrix.local")


def login(client, pw=PW):
    return client.post("/login", data={"password": pw}, follow_redirects=False)


def test_password_hash_and_sessions(tmp_path, auth):
    assert auth.check_password(PW) and not auth.check_password("falsch")
    data = json.loads(auth.path.read_text())
    assert PW not in auth.path.read_text() and set(data) == {"salt", "hash", "secret"}
    if os.name == "posix":
        assert auth.path.stat().st_mode & 0o077 == 0
    token = auth.new_session()
    assert auth.valid_session(token)
    assert not auth.valid_session(token[:-2] + "xx")
    assert not auth.valid_session("garbage") and not auth.valid_session(None)
    with pytest.raises(ValueError):
        auth.set_password("kurz")
    auth.set_password("ein-anderes-pw")  # new password -> old sessions die
    assert not auth.valid_session(token)


def test_session_expires(tmp_path):
    t = [1_000_000.0]
    a = Auth(tmp_path / "auth.json", now=lambda: t[0])
    a.set_password(PW)
    token = a.new_session()
    t[0] += 31 * 86400
    assert not a.valid_session(token)


def test_unconfigured_never_logs_in(tmp_path):
    a = Auth(tmp_path / "auth.json")
    assert not a.configured and not a.check_password("") and not a.valid_session(a.new_session() if a.configured else "x.y")
    with make_client(tmp_path, a) as c:
        assert 'data-mode="setup"' in c.get("/login").text
        assert login(c, "").headers["location"] == "/login?error=1"


def test_routes_need_login(tmp_path, auth):
    with make_client(tmp_path, auth) as c:
        assert c.get("/", follow_redirects=False).headers["location"] == "/login"
        assert c.get("/api/state").status_code == 401
        assert c.patch("/api/settings", json={}).status_code == 401
        assert c.post("/api/system", json={"action": "reboot"}).status_code == 401
        assert c.get("/health").status_code == 200  # public for the deploy health check
        assert c.get("/login").status_code == 200 and 'data-mode="login"' in c.get("/login").text
        with pytest.raises(WebSocketDisconnect) as e:
            with c.websocket_connect("/ws/preview") as ws:
                ws.receive_json()
        assert e.value.code == 4401

        assert login(c, "falsch").headers["location"] == "/login?error=1"
        r = login(c)
        assert r.status_code == 303 and r.headers["location"] == "/"
        cookie = r.headers["set-cookie"].lower()
        assert "httponly" in cookie and "samesite=lax" in cookie and "secure" in cookie
        assert c.get("/api/state").status_code == 200
        assert '<div id="root">' in c.get("/").text
        # The test client opens ws:// and so drops the Secure cookie; browsers send it over wss://.
        session = {"cookie": f"{COOKIE}={c.cookies[COOKIE]}"}
        with c.websocket_connect("/ws/preview", headers=session) as ws:
            assert ws.receive_json() == {"width": 64, "height": 64}

        c.post("/logout")
        assert c.get("/api/state").status_code == 401


def test_cross_origin_writes_rejected(tmp_path, auth):
    with make_client(tmp_path, auth) as c:
        login(c)
        evil = {"Origin": "https://evil.example"}
        assert c.patch("/api/settings", json={"display": {"brightness": 5}}, headers=evil).status_code == 403
        assert c.post("/login", data={"password": PW}, headers=evil).status_code == 403
        ok = {"Origin": "https://matrix.local"}
        assert c.patch("/api/settings", json={"display": {"brightness": 5}}, headers=ok).status_code == 200
        with pytest.raises(WebSocketDisconnect):
            with c.websocket_connect("/ws/preview", headers={**evil, "cookie": f"{COOKIE}={c.cookies[COOKIE]}"}) as ws:
                ws.receive_json()
        assert c.get("/").headers["x-frame-options"] == "DENY"


def test_login_rate_limit(tmp_path, auth):
    with make_client(tmp_path, auth) as c:
        for _ in range(5):
            assert login(c, "falsch").headers["location"] == "/login?error=1"
        login(c, "falsch")
        assert login(c).headers["location"].startswith("/login?error=wait")  # even the right one waits


def test_limiter_backoff():
    t = [0.0]
    lim = LoginLimiter(now=lambda: t[0])
    for _ in range(5):
        assert lim.wait_seconds("a") == 0
        lim.failed("a")
    assert lim.wait_seconds("a") == 2 and lim.wait_seconds("b") == 0
    t[0] += 2
    assert lim.wait_seconds("a") == 0
    lim.succeeded("a")
    assert lim.wait_seconds("a") == 0


def test_system_restart_and_redirect(tmp_path, auth):
    called = []
    with make_client(tmp_path, auth, on_restart=lambda: called.append(1)) as c:
        login(c)
        assert c.post("/api/system", json={"action": "restart"}).json() == {"ok": True}
        assert c.post("/api/system", json={"action": "rm -rf /"}).status_code == 422
    r = TestClient(create_redirect_app(443), base_url="http://matrix.local").get("/callback?code=1", follow_redirects=False)
    assert r.status_code == 301 and r.headers["location"] == "https://matrix.local/callback?code=1"


def test_login_page_notices_password_set_over_ssh(tmp_path):
    a = Auth(tmp_path / "auth.json")
    with make_client(tmp_path, a) as c:
        assert 'data-mode="setup"' in c.get("/login").text
        Auth(tmp_path / "auth.json").set_password(PW)  # what `matrixd passwd` does
        assert 'data-mode="login"' in c.get("/login").text


def test_logout_everywhere(tmp_path, auth):
    other_device = auth.new_session()
    with make_client(tmp_path, auth) as c:
        login(c)
        h = c.get("/health").json()
        assert h["ok"] and "screen" not in h and "frames" not in h  # details only from the Pi itself
        assert c.post("/api/logout-all").json() == {"ok": True}
        assert c.get("/api/state").status_code == 401
    assert not auth.valid_session(other_device)
    assert auth.check_password(PW)  # the password stays
    assert Auth(auth.path).valid_session(other_device) is False  # stored, survives a restart


def test_without_login_everything_is_open(tmp_path):
    client = make_client(tmp_path, None)
    assert client.get("/", follow_redirects=False).status_code == 200
    r = client.get("/login", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/"
    assert client.get("/api/state").status_code == 200
