"""First-run setup: the wizard's API, the device key file, and login using it."""
import pytest
from fastapi.testclient import TestClient

from app import main
from app.config import Settings, settings
from app.routers import setup as setup_router
from app.services import crawler, device_key

KEY = "20240305091522" + "1234567" + "C"        # the shape the security program mints


@pytest.fixture
def env(monkeypatch, tmp_path):
    """A throwaway .env, and settings restored afterwards (reloads rewrite them)."""
    saved = {name: getattr(settings, name) for name in Settings.model_fields}
    path = tmp_path / ".env"
    monkeypatch.setattr(setup_router, "env_file", lambda: path)
    yield path
    for name, value in saved.items():
        object.__setattr__(settings, name, value)


def _blank(monkeypatch):
    for name in ("ANTHROPIC_API_KEY", "THEBELL_ID", "THEBELL_PW", "THEBELL_DEVICE_KEY"):
        monkeypatch.setattr(settings, name, "")
    monkeypatch.setattr(settings, "ONBOARDED", False)


# --- the key file ------------------------------------------------------------

def test_parse_reads_the_minted_key_and_its_date():
    info = device_key.parse(KEY.encode())
    assert info.key == KEY and info.usual_shape
    assert info.issued.strftime("%Y-%m-%d %H:%M") == "2024-03-05 09:15"
    # A trailing newline or a BOM from an editor doesn't matter.
    assert device_key.parse(b"\xef\xbb\xbf" + KEY.encode() + b"\r\n").key == KEY


@pytest.mark.parametrize("data", [b"", b"   \n", b"\x00\x01\x02binary", "한글키".encode(),
                                  b"a" * 2000, b"short", b"two words here"])
def test_parse_refuses_what_cannot_be_a_key(data):
    with pytest.raises(ValueError):
        device_key.parse(data)


def test_describe_never_shows_the_key():
    d = device_key.describe(KEY)
    assert d["set"] and d["issued"] == "2024-03-05"
    assert KEY not in d["masked"] and d["masked"].startswith("2024") and len(d["masked"]) == len(KEY)
    assert device_key.describe("")["set"] is False


# --- the wizard's API --------------------------------------------------------

def test_first_visit_goes_to_the_wizard_until_it_is_finished(env, monkeypatch):
    _blank(monkeypatch)
    client = TestClient(main.app)
    first = client.get("/", follow_redirects=False)
    assert first.status_code == 307 and first.headers["location"] == "/setup"
    page = client.get("/setup")
    assert page.status_code == 200 and 'data-wizard="1"' in page.text

    # Finishing needs an API key.
    r = client.post("/api/setup", json={"ONBOARDED": True})
    assert r.status_code == 400 and not settings.ONBOARDED

    r = client.post("/api/setup", json={
        "ANTHROPIC_API_KEY": "sk-ant-test", "THEBELL_ID": "reader", "THEBELL_PW": "pw",
        "CLAUDE_MODEL": "claude-sonnet-5-5", "AUTO_RUN_TIME": "09:40", "ONBOARDED": True})
    assert r.status_code == 200 and r.json()["onboarded"] is True
    text = env.read_text(encoding="utf-8")
    assert "ONBOARDED=true" in text and "AUTO_RUN_TIME=09:40" in text and "THEBELL_ID=reader" in text
    assert settings.THEBELL_ID == "reader" and settings.AUTO_RUN_TIME == "09:40"
    assert client.get("/", follow_redirects=False).status_code == 200
    assert 'data-wizard="0"' in client.get("/setup").text
    assert 'data-wizard="1"' in client.get("/setup?wizard=1").text


def test_saving_keeps_secrets_that_were_left_blank_and_other_keys(env, monkeypatch):
    _blank(monkeypatch)
    env.write_text("ANTHROPIC_API_KEY=sk-old\nTHEBELL_PW=secret\nSMTP_HOST=mail.local\n", encoding="utf-8")
    client = TestClient(main.app)
    assert client.post("/api/setup", json={"THEBELL_ID": "reader"}).status_code == 200
    text = env.read_text(encoding="utf-8")
    assert "ANTHROPIC_API_KEY=sk-old" in text and "THEBELL_PW=secret" in text
    assert "SMTP_HOST=mail.local" in text and "THEBELL_ID=reader" in text


@pytest.mark.parametrize("body", [{"AUTO_RUN_TIME": "25:00"}, {"AUTO_RUN_TIME": "9:5"},
                                  {"CLAUDE_MODEL": "rm -rf /"}])
def test_bad_values_are_refused_with_a_message(env, monkeypatch, body):
    _blank(monkeypatch)
    r = TestClient(main.app).post("/api/setup", json=body)
    assert r.status_code == 400 and r.json()["message"]
    assert not env.exists()


def test_delivery_dir_can_be_cleared(env, monkeypatch):
    _blank(monkeypatch)
    client = TestClient(main.app)
    client.post("/api/setup", json={"DELIVERY_DIR": r"\\share\clips"})
    assert settings.DELIVERY_DIR == r"\\share\clips"
    client.post("/api/setup", json={"DELIVERY_DIR": ""})
    assert settings.DELIVERY_DIR == ""


def test_uploading_the_key_file_stores_it_and_shows_only_a_mask(env, monkeypatch):
    _blank(monkeypatch)
    client = TestClient(main.app)
    r = client.post("/api/setup/device-key",
                    files={"file": (device_key.FILE_NAME, KEY.encode(), "application/octet-stream")})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["ok"] and body["issued"] == "2024-03-05" and body["notes"] == []
    assert KEY not in r.text
    assert settings.THEBELL_DEVICE_KEY == KEY and f"THEBELL_DEVICE_KEY={KEY}" in env.read_text()

    # The setup page describes it without printing it.
    page = client.get("/setup").text
    assert KEY not in page and "2024-03-05" in page

    assert client.delete("/api/setup/device-key").json()["set"] is False
    assert settings.THEBELL_DEVICE_KEY == ""


def test_a_wrong_file_is_refused_and_an_odd_name_is_flagged(env, monkeypatch):
    _blank(monkeypatch)
    client = TestClient(main.app)
    r = client.post("/api/setup/device-key", files={"file": ("photo.png", b"\x89PNG\r\n\x1a\n" + b"\0" * 64)})
    assert r.status_code == 400 and "아니에요" in r.json()["message"]
    assert settings.THEBELL_DEVICE_KEY == ""
    r = client.post("/api/setup/device-key", files={"file": ("backup.txt", KEY.encode())})
    assert r.status_code == 200 and r.json()["notes"]


def test_device_status_reports_the_program_without_the_key(env, monkeypatch):
    _blank(monkeypatch)
    monkeypatch.setattr(crawler, "cert_agent_running", lambda: True)
    monkeypatch.setattr(crawler, "cert_agent_key", lambda: crawler.CERT_AGENT_NO_KEY)
    r = TestClient(main.app).get("/api/setup/device-status").json()
    assert r["agent"] == {"running": True, "registered": False} and r["file"]["set"] is False
    monkeypatch.setattr(crawler, "cert_agent_running", lambda: False)
    assert TestClient(main.app).get("/api/setup/device-status").json()["agent"]["registered"] is None


# --- login with the uploaded key --------------------------------------------

def test_login_answers_the_device_check_with_the_uploaded_key(monkeypatch):
    monkeypatch.setattr(settings, "THEBELL_ID", "reader")
    monkeypatch.setattr(settings, "THEBELL_PW", "pw")
    monkeypatch.setattr(settings, "THEBELL_DEVICE_KEY", KEY)
    monkeypatch.setattr(crawler, "_load_login_page", lambda d: None)
    monkeypatch.setattr(crawler, "_browser_reaches_agent",
                        lambda d: pytest.fail("the agent is not consulted when a key file is set"))
    monkeypatch.setattr(crawler, "cert_agent_running",
                        lambda: pytest.fail("the agent is not consulted when a key file is set"))
    seen = {}

    def fake_site_login(driver, user_id, password, replies):
        seen["replies"] = replies
        return False, None          # stop right after: we only check what was sent

    monkeypatch.setattr(crawler, "_run_site_login", fake_site_login)
    monkeypatch.setattr(crawler, "_find_login_form_and_fill", lambda *a: False)
    crawler._auto_login_sync(object())
    assert seen["replies"] == {"/INSTALL": "INSTALLED", "/GETCERTKEY": KEY}
    assert crawler.last_login["path"] == "file"


# --- the file exactly as thebellCert.exe writes it ---------------------------
# Write(F, #1 + key): a Chr(1) mark, the key, no line break. /GETCERTKEY serves
# those bytes untouched, so the mark is part of what the login page receives.
REAL_FILE = b"\x01" + KEY.encode()


def test_parse_accepts_the_programs_own_file_and_keeps_its_mark():
    info = device_key.parse(REAL_FILE)
    assert info.key == KEY and info.usual_shape and info.marked
    assert info.served == "\x01" + KEY and info.stored == "%01" + KEY
    assert device_key.served(info.stored) == "\x01" + KEY
    assert device_key.key_of(info.stored) == KEY
    # Older stored values (a bare key) read back as they were.
    assert device_key.served(KEY) == KEY and device_key.key_of(KEY) == KEY


@pytest.mark.parametrize("data", [b"\x00" + KEY.encode(), b"\x02" + KEY.encode(),
                                  b"\x01\x01" + KEY.encode(), b"\x01", b"\x01 "])
def test_only_the_programs_mark_is_allowed_before_the_key(data):
    with pytest.raises(ValueError):
        device_key.parse(data)


def test_uploading_the_real_file_stores_it_printably(env, monkeypatch):
    _blank(monkeypatch)
    client = TestClient(main.app)
    r = client.post("/api/setup/device-key",
                    files={"file": (device_key.FILE_NAME, REAL_FILE, "application/octet-stream")})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["ok"] and body["set"] and body["issued"] == "2024-03-05" and body["notes"] == []
    assert KEY not in r.text
    assert settings.THEBELL_DEVICE_KEY == "%01" + KEY
    assert f"THEBELL_DEVICE_KEY=%01{KEY}\n" in env.read_text()
    assert "\x01" not in env.read_text()
    page = client.get("/setup").text
    assert KEY not in page and "2024-03-05" in page


def test_login_replays_the_file_with_its_mark(monkeypatch):
    monkeypatch.setattr(settings, "THEBELL_ID", "reader")
    monkeypatch.setattr(settings, "THEBELL_PW", "pw")
    monkeypatch.setattr(settings, "THEBELL_DEVICE_KEY", "%01" + KEY)
    monkeypatch.setattr(crawler, "_load_login_page", lambda d: None)
    seen = {}

    def fake_site_login(driver, user_id, password, replies):
        seen["replies"] = replies
        return False, None

    monkeypatch.setattr(crawler, "_run_site_login", fake_site_login)
    monkeypatch.setattr(crawler, "_find_login_form_and_fill", lambda *a: False)
    crawler._auto_login_sync(object())
    assert seen["replies"] == {"/INSTALL": "INSTALLED", "/GETCERTKEY": "\x01" + KEY}
