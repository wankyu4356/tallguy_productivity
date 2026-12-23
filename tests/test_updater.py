"""New versions: which release counts, what is downloaded, when it is put in,
and what the app says about it. The release server is a real one, on this PC."""
import hashlib
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from fastapi.testclient import TestClient

import launcher
from app import main, tray
from app.config import settings
from app.routers import setup as setup_router, update as update_router
from app.services import checkup
from app.utils import instance, updater

SETUP = b"MZ installer " * 50_000


def _release(version, *, data=SETUP, body="", **extra):
    name = f"NewsClipping_Setup_{version}.exe"
    return {"tag_name": f"v{version}", "draft": False, "prerelease": False, "body": body,
            "published_at": "2026-12-23T01:00:00Z",
            "assets": [{"name": name, "size": len(data), "state": "uploaded",
                        "digest": "sha256:" + hashlib.sha256(data).hexdigest(),
                        "browser_download_url": f"@/{name}"}], **extra}


@pytest.fixture
def server(monkeypatch):
    """A release page: set .releases, .files and .status."""
    class Page:
        releases, files, status, seen = [], {}, 200, []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            page.seen.append((self.path, dict(self.headers)))
            if self.path == "/releases.json":
                body = json.dumps(page.releases).replace("@/", f"http://127.0.0.1:{port}/").encode()
            else:
                body = page.files.get(self.path[1:], SETUP)
            self.send_response(page.status)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    page = Page()
    page.seen = []
    page.files = {}
    http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = http.server_address[1]
    threading.Thread(target=http.serve_forever, args=(0.02,), daemon=True).start()
    monkeypatch.setenv("CLIPPER_UPDATE_SOURCE", f"http://127.0.0.1:{port}/releases.json")
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    monkeypatch.setattr(updater, "VERSION", "1.0.0")
    yield page
    http.shutdown()
    http.server_close()


@pytest.fixture
def installed(server, monkeypatch, tmp_path):
    """An installed copy; what it starts is only noted down."""
    started = []
    monkeypatch.setattr(updater, "kind", lambda: "installed")
    monkeypatch.setattr(updater, "app_dir", lambda: tmp_path / "앱 폴더")
    monkeypatch.setattr(updater, "data_path", lambda *p: tmp_path.joinpath("앱 폴더", *p))
    monkeypatch.setattr(updater.procs, "start", lambda command, cwd=None, **env: started.append(command))
    server.started = started
    return server


def _wait(done, seconds=10):
    until = time.time() + seconds
    while not done() and time.time() < until:
        time.sleep(0.02)
    assert done()


# --- which release ------------------------------------------------------------------
def test_the_highest_version_counts_not_the_latest_release(server):
    server.releases = [_release("1.0.9"), _release("1.10.0"), _release("1.9.0")]
    s = updater.check()
    assert s["available"] and s["latest"]["version"] == "1.10.0" and s["error"] == ""
    assert s["latest"]["published"] == "2026-12-23"


@pytest.mark.parametrize("release", [
    _release("2.0.0", draft=True), _release("2.0.0", prerelease=True), _release("2.0.0", assets=[]),
    _release("2.0"), {**_release("2.0.0"), "assets": [{**_release("2.0.0")["assets"][0], "digest": None}]},
    {**_release("2.0.0"), "assets": [{**_release("2.0.0")["assets"][0],
                                      "browser_download_url": "https://example.com/NewsClipping_Setup_2.0.0.exe"}]},
    {**_release("2.0.0"), "assets": [{**_release("2.0.0")["assets"][0], "state": "starter"}]},
])
def test_an_unfinished_or_foreign_release_is_passed_over(server, release):
    server.releases = [release]
    assert updater.check()["latest"] is None


def test_the_same_or_an_older_version_is_no_update(server):
    server.releases = [_release("1.0.0"), _release("0.9.0")]
    s = updater.check()
    assert s["latest"]["version"] == "1.0.0" and not s["available"]


def test_the_notes_are_the_bullet_points_in_plain_words(server):
    server.releases = [_release("1.1.0", body="## 바뀐 점\n\n- **자동 실행**이 `배터리`에서도 돼요\n* 둘째\n\n전체: https://x")]
    assert updater.check()["latest"]["notes"] == ["자동 실행이 배터리에서도 돼요", "둘째"]


def test_nothing_about_this_pc_is_sent(server):
    server.releases = [_release("1.1.0")]
    updater.check()
    path, headers = server.seen[0]
    assert path == "/releases.json" and headers["User-Agent"] == "app-updater"
    assert set(headers) <= {"Accept-Encoding", "Host", "User-Agent", "Accept", "Connection"}


@pytest.mark.parametrize("status, words", [(403, "한 시간쯤 뒤"), (500, "이상한 답")])
def test_a_refusal_is_told_and_what_was_known_stays(server, status, words):
    server.releases = [_release("1.1.0")]
    updater.check()
    server.status = status
    s = updater.check()
    assert words in s["error"] and s["available"]


def test_without_a_connection_it_says_so(monkeypatch):
    s = updater.check()             # conftest points it at a port nobody answers
    assert "연결하지 못했어요" in s["error"] and s["latest"] is None


def test_only_a_server_on_this_pc_can_stand_in_for_github(monkeypatch):
    monkeypatch.setenv("CLIPPER_UPDATE_SOURCE", "http://evil.example/releases.json")
    assert updater._source() == (updater._API, updater._FILES)
    monkeypatch.setenv("CLIPPER_UPDATE_SOURCE", "http://127.0.0.1:8080@evil.example/releases.json")
    assert updater._source() == (updater._API, updater._FILES)


# --- the download ------------------------------------------------------------------------
def test_a_download_is_kept_only_when_it_is_the_published_file(installed):
    installed.releases = [_release("1.1.0")]
    latest = updater.check()["latest"]
    installed.files[latest["file"]] = SETUP[:-1] + b"X"
    with pytest.raises(updater.UpdateError, match="다른|달라"):
        updater.fetch(latest)
    installed.files[latest["file"]] = SETUP + b"more"
    with pytest.raises(updater.UpdateError):
        updater.fetch(latest)
    assert list(updater.folder().glob("NewsClipping_Setup_*")) == []


def test_a_finished_download_is_used_again_and_an_old_one_goes(installed):
    installed.releases = [_release("1.1.0")]
    latest = updater.check()["latest"]
    updater.folder().mkdir(parents=True, exist_ok=True)
    old = [updater.folder() / name for name in ("NewsClipping_Setup_1.0.5.exe", "TheBellNewsClipper_Setup_1.0.2.exe")]
    for file in old:
        file.write_bytes(b"old")
    seen = []
    path = updater.fetch(latest, seen.append)
    assert path.read_bytes() == SETUP and not any(file.exists() for file in old) and seen[-1] == 100
    asked = len(installed.seen)
    assert updater.fetch(latest) == path and len(installed.seen) == asked


# --- putting it in -----------------------------------------------------------------------------
@pytest.fixture
def client(installed, monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "STATE_DIR", tmp_path / "state")
    monkeypatch.setattr(settings, "PORT", 8123)
    monkeypatch.setattr(update_router, "busy", lambda: installed.busy)
    monkeypatch.setattr(instance, "_quit", lambda: installed.closed.append(True))
    installed.busy, installed.closed = "", []
    installed.releases = [_release("1.1.0", body="- 새 기능")]
    return TestClient(main.app)


def test_from_the_page_to_the_installer(client, installed, tmp_path):
    assert client.post("/api/update/check", json={}).json()["latest"]["version"] == "1.1.0"
    r = client.post("/api/update/install", json={"version": "1.1.0"})
    assert r.status_code == 200 and r.json()["job"]["stage"] in ("download", "install")
    _wait(lambda: installed.closed)
    command = installed.started[0]
    assert command[0].endswith("NewsClipping_Setup_1.1.0.exe")
    assert "/SILENT" in command and f"/DIR={tmp_path / '앱 폴더'}" in command and "/UPDATE=1" in command
    run = json.loads((updater.folder() / "running.json").read_text(encoding="utf-8"))
    assert run["from"] == "1.0.0" and run["to"] == "1.1.0" and run["port"] == 8123 and run["show"] is False


def test_never_in_the_middle_of_a_clipping(client, installed):
    client.post("/api/update/check", json={})
    installed.busy = "자동 클리핑"
    r = client.post("/api/update/install", json={"version": "1.1.0"})
    assert r.status_code == 409 and "자동 클리핑이 끝난" in r.json()["message"]
    assert installed.started == [] and updater.status()["job"] is None


def test_a_clipping_begun_during_the_download_is_not_cut_off(client, installed, monkeypatch):
    fetch = updater.fetch

    def fetch_and_meanwhile(latest, on_progress):
        path = fetch(latest, on_progress)
        installed.busy = "지금 하고 있는 클리핑"
        return path
    monkeypatch.setattr(updater, "fetch", fetch_and_meanwhile)
    client.post("/api/update/check", json={})
    client.post("/api/update/install", json={"version": "1.1.0"})
    _wait(lambda: (updater.status()["job"] or {}).get("stage") == "error")
    assert "클리핑이 시작" in updater.status()["job"]["error"]
    assert installed.started == [] and installed.closed == []
    installed.busy = ""
    monkeypatch.setattr(updater, "fetch", fetch)
    assert client.post("/api/update/install", json={"version": "1.1.0"}).status_code == 200
    _wait(lambda: installed.closed)


def test_only_the_version_that_was_shown(client, installed):
    client.post("/api/update/check", json={})
    installed.releases = [_release("1.2.0")]
    client.post("/api/update/check", json={})
    assert client.post("/api/update/install", json={"version": "1.1.0"}).status_code == 409


def test_a_failed_download_can_be_tried_again(client, installed):
    client.post("/api/update/check", json={})
    installed.status = 500
    client.post("/api/update/install", json={"version": "1.1.0"})
    _wait(lambda: (updater.status()["job"] or {}).get("stage") == "error")
    assert "이상한 답" in updater.status()["job"]["error"] and installed.closed == []
    installed.status = 200
    assert client.post("/api/update/install", json={"version": "1.1.0"}).status_code == 200
    _wait(lambda: installed.closed)


def test_a_loose_executable_opens_the_installer_and_stays(client, installed, monkeypatch, tmp_path):
    monkeypatch.setattr(updater, "kind", lambda: "portable")
    client.post("/api/update/check", json={})
    client.post("/api/update/install", json={"version": "1.1.0"})
    _wait(lambda: (updater.status()["job"] or {}).get("stage") == "handed")
    assert installed.started[0][1:] == [f"/OLDCOPY={tmp_path / '앱 폴더'}"] and installed.closed == []
    assert not (updater.folder() / "running.json").exists()


def test_the_source_is_updated_by_its_batch_file(client, monkeypatch):
    monkeypatch.setattr(updater, "kind", lambda: "source")
    client.post("/api/update/check", json={})
    r = client.post("/api/update/install", json={"version": "1.1.0"})
    assert r.status_code == 400 and "실행.bat" in r.json()["message"]


# --- and back again ------------------------------------------------------------------------------
def test_the_new_copy_knows_it_worked_and_clears_up(installed, monkeypatch):
    latest = {"version": "1.1.0", "file": "NewsClipping_Setup_1.1.0.exe"}
    updater.folder().mkdir(parents=True, exist_ok=True)
    setup = updater.folder() / latest["file"]
    setup.write_bytes(SETUP)
    assert updater.hand_over(setup, latest, port=8001)
    monkeypatch.setattr(updater, "VERSION", "1.1.0")
    done = updater.finish()
    assert done["ok"] and done["from"] == "1.0.0" and done["to"] == "1.1.0" and done["port"] == 8001
    assert updater.finish() is None and not setup.exists()
    assert updater.status()["last"]["ok"]


def test_the_old_copy_knows_it_did_not(installed):
    updater.folder().mkdir(parents=True, exist_ok=True)
    updater.hand_over(updater.folder() / "x.exe", {"version": "1.1.0"}, port=8001)
    done = updater.finish()
    assert not done["ok"] and updater.status()["last"]["to"] == "1.1.0"


def test_quitting_from_outside(client, installed):
    installed.busy = "지금 하고 있는 클리핑"
    assert client.post("/api/app/quit", json={}).status_code == 409 and installed.closed == []
    assert client.post("/api/app/quit", json={"force": True}).status_code == 200
    _wait(lambda: installed.closed)


def test_the_check_can_be_left_to_the_person(client, installed, monkeypatch, tmp_path):
    env = tmp_path / "check.env"
    monkeypatch.setattr(setup_router, "env_file", lambda: env)
    monkeypatch.setattr(settings, "UPDATE_CHECK", True)
    assert client.post("/api/update/auto", json={"enabled": False}).json()["auto"] is False
    assert "UPDATE_CHECK=false" in env.read_text(encoding="utf-8")


def test_where_a_new_version_shows_up(client, installed, monkeypatch):
    monkeypatch.setattr(settings, "ANTHROPIC_API_KEY", "x")
    monkeypatch.setattr(settings, "ONBOARDED", True)
    client.post("/api/update/check", json={})
    page = client.get("/").text
    assert "1.1.0 버전이 나왔어요" in page and "새 기능" in page
    row = checkup._app_version()
    assert row.status == "warn" and "1.1.0" in row.detail and row.href == "/setup#update"
    monkeypatch.setattr(updater, "VERSION", "1.1.0")
    assert "버전이 나왔어요" not in client.get("/").text and checkup._app_version().status == "ok"


def test_the_tray_brings_it_up_once(client, installed, monkeypatch):
    class Icon:
        HAS_NOTIFICATION = True
        said, menus = [], 0

        def notify(self, message, title):
            self.said.append((title, message))

        def update_menu(self):
            self.menus += 1

    t = tray.Tray.__new__(tray.Tray)
    t.icon, t._newer, t._focus = Icon(), "", "/"
    client.post("/api/update/check", json={})
    t.poll_update()
    t.poll_update()
    assert len(t.icon.said) == 1 and "1.1.0" in t.icon.said[0][1]
    assert t._newer == "1.1.0" and t._focus == "/setup#update" and t.icon.menus == 1


# --- --update, when the app may not even start -----------------------------------------------------
@pytest.fixture
def boxes(installed, monkeypatch):
    shown = []
    from app.utils import console
    monkeypatch.setattr(console, "message_box", lambda text, *a, **k: shown.append(text) or True)
    monkeypatch.setattr(instance, "running_url", lambda wait=0: None)
    monkeypatch.setattr(launcher.webbrowser, "open", lambda url: shown.append(url))
    return shown


def test_update_from_the_start_menu(installed, boxes):
    installed.releases = [_release("1.1.0")]
    assert launcher._update() == 0
    assert "새 버전 1.1.0" in boxes[0] and "/SILENT" in installed.started[0]
    assert json.loads((updater.folder() / "running.json").read_text(encoding="utf-8"))["show"] is True


def test_update_from_the_start_menu_without_anything_new(installed, boxes):
    installed.releases = [_release("1.0.0")]
    assert launcher._update() == 0 and "최신 버전" in boxes[0] and installed.started == []


def test_update_uses_the_page_of_a_running_app(installed, boxes, monkeypatch):
    monkeypatch.setattr(instance, "running_url", lambda wait=0: "http://localhost:8000")
    assert launcher._update() == 0 and boxes == ["http://localhost:8000/setup?look=1#update"]
