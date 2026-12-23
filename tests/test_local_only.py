"""Other websites open in the browser cannot use this app through it."""
import pytest
from fastapi.testclient import TestClient

from app import main
from app.config import settings
from app.routers import setup as setup_router
from app.services import device_key
from app.utils import local_only

HERE = "http://localhost:8000"
KEY = "202403050915221234567C"
FILE = {"file": (device_key.FILE_NAME, KEY.encode(), "application/octet-stream")}


@pytest.fixture
def client(monkeypatch, tmp_path):
    env = tmp_path / ".env"
    env.write_text("THEBELL_DEVICE_KEY=\nONBOARDED=true\n", encoding="utf-8")
    monkeypatch.setattr(setup_router, "env_file", lambda: env)
    monkeypatch.setattr(settings, "THEBELL_DEVICE_KEY", "")
    return TestClient(main.app, base_url=HERE, client=("127.0.0.1", 50123))


@pytest.mark.parametrize("origin", ["https://news.example", "http://localhost:3000",
                                    "http://localhost.evil.example:8000", "null", ""])
def test_a_page_elsewhere_cannot_replace_the_device_key(client, origin):
    r = client.post("/api/setup/device-key", files=FILE, headers={"Origin": origin})
    assert r.status_code == 403 and r.json()["ok"] is False
    assert "다른 웹사이트" in r.json()["message"]
    assert settings.THEBELL_DEVICE_KEY == ""


def test_the_apps_own_page_and_programs_on_this_pc_still_can(client):
    assert client.post("/api/setup/device-key", files=FILE, headers={"Origin": HERE}).json()["ok"]
    assert client.delete("/api/setup/device-key").json()["ok"]              # a script: no Origin


def test_opened_as_an_address_or_on_another_port(client):
    for base in ("http://127.0.0.1:8003", "http://[::1]:8001"):
        c = TestClient(main.app, base_url=base)
        assert c.delete("/api/setup/device-key", headers={"Origin": base}).status_code == 200
        assert c.delete("/api/setup/device-key", headers={"Origin": HERE}).status_code == 403


@pytest.mark.parametrize("method, path", [
    ("post", "/api/check/thebell"), ("post", "/api/generate/x"), ("post", "/api/reclassify/x"),
    ("post", "/api/setup/watchlist"), ("delete", "/api/setup/watchlist"), ("delete", "/api/setup/device-key"),
])
def test_requests_that_need_no_json_are_covered_too(client, method, path):
    r = getattr(client, method)(path, headers={"Origin": "https://news.example"})
    assert r.status_code == 403


def test_a_domain_pointed_at_this_pc_gets_nothing(client):
    """DNS rebinding: the page and the address match, but the name isn't ours."""
    evil = TestClient(main.app, base_url="http://rebind.example:8000")
    assert evil.get("/setup").status_code == 403
    assert evil.delete("/api/setup/device-key",
                       headers={"Origin": "http://rebind.example:8000"}).status_code == 403


def test_looking_is_free_from_anywhere(client):
    """Links to the app work, and what they return stays unreadable to the other page."""
    r = client.get("/api/ping", headers={"Origin": "https://news.example"})
    assert r.status_code == 200 and "access-control-allow-origin" not in r.headers


@pytest.mark.parametrize("host, own", [
    ("localhost:8000", True), ("LOCALHOST", True), ("127.0.0.1:8000", True), ("[::1]:8000", True),
    ("192.168.0.20:8000", True), ("news.example:8000", False), ("localhost.example", False), ("", False),
])
def test_own_names(host, own):
    assert local_only.is_own_name(host) is own
