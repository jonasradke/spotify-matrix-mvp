import asyncio
import json
import os

import httpx
import pytest
from fastapi.testclient import TestClient

from matrixd.auth import COOKIE, Auth, Pairing
from matrixd.config import SettingsStore
from matrixd.credentials import SecretStore
from matrixd.display.driver import EmulatorDriver
from matrixd.state import AppState
from matrixd.updater import Updater, github_repo, installed_commit
from matrixd.web.server import create_app

PW = "neues-passwort"


def make(tmp_path, **kw):
    preview = EmulatorDriver()
    preview.bind_loop(asyncio.new_event_loop())
    state = AppState()
    auth = Auth(tmp_path / "auth.json")
    pairing = Pairing()
    state.pairing_code = pairing.code
    creds = SecretStore(tmp_path / "secrets.json")
    app = create_app(SettingsStore(tmp_path / "s.json"), state, preview, auth=auth, pairing=pairing,
                     credentials=creds, **kw)
    return TestClient(app, base_url="https://matrix.local"), state, auth, pairing, creds


def setup_post(c, code, pw=PW, pw2=None):
    return c.post("/setup", data={"code": code, "password": pw, "password2": pw2 or pw}, follow_redirects=False)


def test_pairing_code_changes_after_failures(monkeypatch):
    codes = iter(["111111", "222222", "333333"])
    monkeypatch.setattr(Pairing, "_new", staticmethod(lambda: next(codes)))
    p = Pairing()
    assert p.code == "111111"
    for _ in range(Pairing.MAX_TRIES - 1):
        assert not p.check("999999")
    assert p.code == "111111"
    assert not p.check("999999")
    assert p.code == "222222"  # too many wrong tries: new code
    assert p.check("222 222")  # spaces are fine
    assert p.code == "333333"  # single use


def test_first_setup_with_panel_code(tmp_path):
    c, state, auth, pairing, _ = make(tmp_path)
    with c:
        assert 'data-mode="setup"' in c.get("/login").text
        assert c.get("/api/state").status_code == 401
        assert setup_post(c, "000000" if pairing.code != "000000" else "111111").headers["location"] == "/login?error=code"
        assert setup_post(c, pairing.code, "kurz").headers["location"] == "/login?error=short"
        assert setup_post(c, pairing.code, PW, PW + "x").headers["location"] == "/login?error=mismatch"
        r = setup_post(c, pairing.code)
        assert r.headers["location"] == "/?welcome=1" and COOKIE in r.headers["set-cookie"]
        assert auth.configured and auth.check_password(PW) and state.pairing_code is None
        assert c.get("/api/state").status_code == 200
        # once a password exists, /setup cannot be used to take over
        assert setup_post(c, pairing.code, "boeser-wolf").headers["location"] == "/login"
        assert auth.check_password(PW)


def test_change_password(tmp_path):
    c, _, auth, pairing, _ = make(tmp_path)
    with c:
        setup_post(c, pairing.code)
        assert c.post("/api/password", json={"current": "falsch", "new": "anderes-pw"}).status_code == 400
        assert c.post("/api/password", json={"current": PW, "new": "kurz"}).status_code == 422
        r = c.post("/api/password", json={"current": PW, "new": "anderes-pw"})
        assert r.status_code == 200 and auth.check_password("anderes-pw")
        assert c.get("/api/state").status_code == 200  # this browser got a fresh session


def test_credentials_api_never_returns_secrets(tmp_path):
    c, _, _, pairing, creds = make(tmp_path)
    with c:
        setup_post(c, pairing.code)
        cid, secret = "a" * 32, "b" * 32
        r = c.patch("/api/credentials", json={"spotify_client_id": cid, "spotify_client_secret": secret,
                                               "mqtt_enabled": True, "mqtt_host": "10.0.0.4", "mqtt_password": "pw"})
        assert r.status_code == 200
        body = r.text
        assert secret not in body and '"pw"' not in body
        info = r.json()["credentials"]
        assert info["spotify_client_id"] == cid and info["spotify_client_secret"] is True and info["mqtt_password"] is True
        assert creds.current.spotify_client_secret == secret
        assert c.patch("/api/credentials", json={"spotify_client_id": "zu-kurz"}).status_code == 400
        assert c.patch("/api/credentials", json={"mqtt_port": 99999}).status_code == 400
        assert c.patch("/api/credentials", json={"evil": 1}).status_code == 400
        assert c.get("/api/setup").json()["redirect_uri"] == "https://matrix.local/callback"


def test_secret_store_file_and_env_import(tmp_path):
    env = tmp_path / ".env"
    env.write_text("SPOTIPY_CLIENT_ID=" + "c" * 32 + "\nSPOTIPY_CLIENT_SECRET=" + "d" * 32 + "\n"
                   "SPOTIFY_REDIRECT_URI=https://matrix.local/callback\n")
    store = SecretStore(tmp_path / "secrets.json", env_file=env)
    assert store.current.spotify_client_id == "c" * 32 and store.current.spotify_client_secret == "d" * 32
    if os.name == "posix":
        assert (tmp_path / "secrets.json").stat().st_mode & 0o077 == 0
    store.update({"spotify_client_id": "e" * 32})
    again = SecretStore(tmp_path / "secrets.json", env_file=env)  # .env does not overwrite later changes
    assert again.current.spotify_client_id == "e" * 32


def test_git_helpers(tmp_path):
    git = tmp_path / ".git"
    (git / "refs" / "heads").mkdir(parents=True)
    sha = "0123456789abcdef0123456789abcdef01234567"
    (git / "HEAD").write_text(sha + "\n")
    assert installed_commit(tmp_path) == sha
    (git / "HEAD").write_text("ref: refs/heads/main\n")
    (git / "packed-refs").write_text(f"# pack\n{sha} refs/heads/main\n")
    assert installed_commit(tmp_path) == sha
    (git / "config").write_text('[core]\n\tbare = false\n[remote "origin"]\n\turl = https://github.com/someone/thing.git\n')
    assert github_repo(tmp_path) == "someone/thing"
    assert installed_commit(tmp_path / "nope") is None


def test_update_check_and_request(tmp_path):
    app_dir = tmp_path / "app"
    (app_dir / ".git").mkdir(parents=True)
    cur = "1" * 40
    (app_dir / ".git" / "HEAD").write_text(cur)

    def handler(request):
        assert f"/compare/{cur}...main" in request.url.path
        return httpx.Response(200, json={"status": "ahead", "ahead_by": 2, "commits": [
            {"sha": "2" * 40, "commit": {"message": "Erste Änderung\n\nDetails"}},
            {"sha": "3" * 40, "commit": {"message": "Zweite Änderung"}}]})

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            u = Updater(tmp_path / "data", http, app_dir=app_dir)
            a = await u.check()
            assert (a.sha, a.behind, a.changes) == ("3" * 40, 2, ["Zweite Änderung", "Erste Änderung"])
            u.request_install()
            assert json.loads(u.request_file.read_text())["branch"] == "main" and u.pending()

    asyncio.run(go())


def test_update_routes(tmp_path):
    class FakeUpdater:
        available = None
        check_error = None
        requested = False

        def current(self): return "a" * 40
        def managed(self): return True
        def last_result(self): return {"state": "ok"}
        def pending(self): return self.requested
        async def check(self): self.check_error = "GitHub nicht erreichbar"
        def request_install(self): self.requested = True

    up = FakeUpdater()
    c, state, _, pairing, _ = make(tmp_path, updater=up)
    with c:
        setup_post(c, pairing.code)
        assert c.get("/api/update").json()["current"] == "a" * 40
        assert c.post("/api/update/check").json()["check_error"] == "GitHub nicht erreichbar"
        assert c.post("/api/update/install").json()["pending"] is True
        assert up.requested and state.updating
        assert c.get("/api/state").json()["commit"] == "aaaaaaa"


def test_legacy_import(tmp_path):
    from matrixd.config import SettingsStore
    from matrixd.legacy import import_legacy

    old = tmp_path / "old"
    old.mkdir()
    (old / "settings.json").write_text(json.dumps({
        "brightness": 55, "show_progress": True, "progress_color": "#FF0000", "idle_mode": "clock_date",
        "idle_color": "#00FF00", "idle_block_start": "23:00", "idle_block_end": "07:00", "matrix_rows": 64,
        "matrix_cols": 64, "gpio_slowdown": 2, "limit_refresh_rate_hz": 165, "pwm_lsb_nanoseconds": 75,
        "chain_length": 1, "parallel": 1, "show_refresh_rate": False}))
    (old / ".env").write_text("SPOTIPY_CLIENT_ID=" + "a" * 32 + "\nSPOTIPY_CLIENT_SECRET=" + "b" * 32 + "\n")
    (old / ".cache").write_text(json.dumps({"access_token": "AT", "token_type": "Bearer", "expires_in": 3600,
                                             "scope": "x", "expires_at": 1700000000, "refresh_token": "RT"}))
    (old / "cert.pem").write_text("CERT")
    (old / "key.pem").write_text("KEY")
    data = tmp_path / "data"
    done = import_legacy(old, data)
    assert done == ["settings", "spotify keys", "spotify login", "certificate"]
    s = SettingsStore(data / "settings.json").current
    assert (s.display.brightness, s.display.show_progress, s.display.progress_color) == (55, True, "#FF0000")
    assert (s.idle.mode, s.idle.quiet_start, s.idle.quiet_end) == ("clock_info", "23:00", "07:00")
    m = s.matrix
    assert (m.width, m.height, m.hardware_mapping, m.parallel_reversed, m.gpio_slowdown) == (64, 64, "adafruit-hat-pwm", False, 2)
    assert m.limit_refresh_rate_hz == 0  # measured on the first start, not the old fixed 165 Hz
    assert json.loads((data / "spotify_token.json").read_text())["refresh_token"] == "RT"
    assert json.loads((data / "secrets.json").read_text())["spotify_client_secret"] == "b" * 32
    assert (data / "tls" / "cert.pem").read_text() == "CERT"


def test_legacy_import_without_files(tmp_path):
    from matrixd.config import SettingsStore
    from matrixd.legacy import import_legacy

    (tmp_path / "old").mkdir()
    assert import_legacy(tmp_path / "old", tmp_path / "data") == ["settings (defaults)"]
    assert SettingsStore(tmp_path / "data" / "settings.json").current.matrix.hardware_mapping == "adafruit-hat-pwm"


def test_display_error_is_reported_and_retry_offered(tmp_path):
    called = []
    c, state, auth, pairing, _ = make(tmp_path, on_display_retry=lambda: called.append(1))
    with c:
        assert c.get("/health").json()["display"] == "ok"
        state.display_error = "Die Matrix konnte nicht gestartet werden: x"
        assert c.get("/health").json()["display"] == "error"  # the web UI itself stays up
        setup_post(c, pairing.code)
        assert c.get("/api/state").json()["display_error"].startswith("Die Matrix")
        assert c.post("/api/display/retry", json={}).status_code == 200


def test_display_retry_unavailable_in_emulator(tmp_path):
    c, state, auth, pairing, _ = make(tmp_path)
    with c:
        setup_post(c, pairing.code)
        assert c.post("/api/display/retry", json={}).status_code == 501
