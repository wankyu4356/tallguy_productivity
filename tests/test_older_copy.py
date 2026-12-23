"""Taking over the settings and records of a copy used before the installed one."""
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import main
from app.auto import schedule
from app.config import settings
from app.routers import setup as setup_router
from app.services import folder_picker, older_copy
from app.utils import autostart

EXE = older_copy.EXE


@pytest.fixture
def pc(tmp_path, monkeypatch):
    """The installed app in tmp_path/new, freshly started; a home folder."""
    new, home = tmp_path / "new", tmp_path / "home"
    new.mkdir()
    home.mkdir()
    for name in ("THEBELL_ID", "DELIVERY_DIR", "ANTHROPIC_API_KEY", "THEBELL_PW"):
        monkeypatch.setattr(settings, name, "")
    monkeypatch.setattr(settings, "ONBOARDED", False)
    for name, folder in (("STATE_DIR", "state"), ("BROWSER_PROFILE_DIR", "browser_profile"),
                         ("AUTO_PROFILE_DIR", "browser_profile_auto")):
        monkeypatch.setattr(settings, name, new / folder)
        monkeypatch.setenv(name, str(new / folder))         # the settings are read again on the way
    monkeypatch.setattr(older_copy, "app_dir", lambda: new)
    monkeypatch.setattr(older_copy, "data_path", lambda *p: new.joinpath(*p))
    monkeypatch.setattr(setup_router, "env_file", lambda: new / ".env")
    monkeypatch.setattr(Path, "home", lambda: home)
    monkeypatch.setattr(autostart, "registered", lambda: "")
    monkeypatch.setattr(schedule, "available", lambda: False)
    return tmp_path


def _old(folder: Path, **env) -> Path:
    """A folder where the app was used for a while."""
    for part in ("state", "eval", "browser_profile/Default/Cache", "browser_profile/Default/Network"):
        (folder / part).mkdir(parents=True, exist_ok=True)
    (folder / EXE).write_bytes(b"MZ")
    values = {"THEBELL_ID": "tester", "AUTO_RUN_TIME": "09:40", "ONBOARDED": "true",
              "ANTHROPIC_API_KEY": "sk-ant-x", "OUTPUT_DIR": str(folder / "output"),
              "DELIVERY_DIR": "S:\\클리핑", **env}
    (folder / ".env").write_text("# 설정\n" + "\n".join(f"{k}={v}" for k, v in values.items()), encoding="utf-8")
    for name, data in {"watchlist.json": {"companies": []}, "ledger.json": {"1": "r"}, "state.json": {"w": 1},
                       "instance.json": {"pid": 1}, "auto.lock": {}, "schedule.json": {"enabled": True}}.items():
        (folder / "state" / name).write_text(json.dumps(data), encoding="utf-8")
    (folder / "eval" / "20261201_classify.json").write_text("{}", encoding="utf-8")
    (folder / "browser_profile" / "Default" / "Network" / "Cookies").write_bytes(b"cookies")
    (folder / "browser_profile" / "Default" / "Cache" / "data_0").write_bytes(b"x" * 1000)
    return folder


def test_the_old_folder_is_found_in_the_usual_places(pc):
    _old(pc / "home" / "tallguy_productivity" / "dist")
    (pc / "home" / "tallguy_productivity" / "launcher.py").write_text("")
    (pc / "home" / "Documents" / "무관한 폴더").mkdir(parents=True)
    found = older_copy.find()
    assert [f["path"] for f in found] == [str(pc / "home" / "tallguy_productivity" / "dist")]
    assert found[0]["holds"] == ["설정", "관심 목록", "전달 기록", "고친 사례", "로그인 상태"]


def test_what_windows_knows_and_what_the_installer_saw_count_too(pc, monkeypatch):
    a, b = _old(pc / "D" / "클리퍼"), _old(pc / "E" / "other")
    monkeypatch.setattr(autostart, "registered", lambda: f'"{a / EXE}" --background')
    (pc / "new" / "state").mkdir()
    (pc / "new" / "state" / "older_copy.txt").write_text(f"\ufeff{b / EXE}\n", encoding="utf-8")
    assert {f["path"] for f in older_copy.find()} == {str(a), str(b)}


def test_this_copy_and_empty_folders_do_not_count(pc, monkeypatch):
    _old(pc / "new")
    (pc / "home" / "x").mkdir()
    (pc / "home" / "x" / EXE).write_bytes(b"MZ")
    monkeypatch.setattr(autostart, "registered", lambda: f'"{pc / "new" / EXE}" --background')
    assert older_copy.find() == []
    assert older_copy.look(pc / "new") is None


def test_someone_elses_env_is_not_ours(pc):
    other = pc / "home" / "other-project"
    other.mkdir()
    (other / ".env").write_text("SECRET=1", encoding="utf-8")
    assert older_copy.describe(other) is None


def test_bringing_everything_over(pc):
    old = _old(pc / "home" / "clip")
    client = TestClient(main.app)
    assert client.get("/api/setup/older").json()["found"][0]["path"] == str(old)
    r = client.post("/api/setup/older/bring", json={"path": str(old)}).json()
    assert r["ok"] and r["onboarded"] and r["left"] == []
    assert {"설정", "관심 목록", "전달 기록", "고친 사례", "로그인 상태"} == set(r["brought"])
    new = pc / "new"
    env = (new / ".env").read_text(encoding="utf-8")
    assert "THEBELL_ID=tester" in env and "DELIVERY_DIR=S:\\클리핑" in env and "OUTPUT_DIR" not in env
    assert settings.THEBELL_ID == "tester" and settings.AUTO_RUN_TIME == "09:40"
    names = {p.name for p in (new / "state").iterdir()}
    assert {"watchlist.json", "ledger.json", "state.json"} <= names
    assert not names & {"instance.json", "auto.lock", "schedule.json"}
    assert (new / "browser_profile" / "Default" / "Network" / "Cookies").read_bytes() == b"cookies"
    assert not (new / "browser_profile" / "Default" / "Cache").exists()
    assert (old / ".env").exists() and (old / "state" / "watchlist.json").exists()      # a copy, not a move


def test_what_this_copy_already_has_stays(pc):
    old = _old(pc / "home" / "clip")
    (pc / "new" / "state").mkdir()
    (pc / "new" / "state" / "watchlist.json").write_text('{"mine": 1}', encoding="utf-8")
    (pc / "new" / "browser_profile" / "Default").mkdir(parents=True)
    done = older_copy.bring_records(old)
    assert json.loads((pc / "new" / "state" / "watchlist.json").read_text(encoding="utf-8")) == {"mine": 1}
    assert "관심 목록" not in done["brought"] and "로그인 상태" not in done["brought"] + done["left"]


def test_a_profile_still_in_use_is_left_and_said_so(pc, monkeypatch):
    old = _old(pc / "home" / "clip")

    def locked(*args, **kwargs):
        raise PermissionError(13, "in use")

    monkeypatch.setattr(older_copy.shutil, "copytree", locked)
    done = older_copy.bring_records(old)
    assert done["left"] == ["로그인 상태"] and not (pc / "new" / "browser_profile").exists()


def test_the_daily_run_and_the_start_with_windows_move_along(pc, monkeypatch):
    old = _old(pc / "home" / "clip")
    calls = []
    monkeypatch.setattr(schedule, "available", lambda: True)
    monkeypatch.setattr(schedule, "_registered_target", lambda name=None: old / EXE)
    monkeypatch.setattr(schedule, "turn_on", lambda: calls.append("schedule"))
    monkeypatch.setattr(older_copy.sys, "platform", "win32")
    monkeypatch.setattr(autostart, "registered", lambda: f'"{old / EXE}" --background')
    monkeypatch.setattr(autostart, "set_enabled", lambda on: calls.append("autostart") or True)
    assert older_copy.take_over(old) == ["매일 자동 클리핑", "Windows 시작할 때 같이 켜기"]
    assert calls == ["schedule", "autostart"]
    assert json.loads((old / "state" / "schedule.json").read_text(encoding="utf-8"))["enabled"] is False


def test_a_run_that_was_off_stays_off(pc, monkeypatch):
    old = _old(pc / "home" / "clip")
    (old / "state" / "schedule.json").write_text('{"enabled": false}', encoding="utf-8")
    monkeypatch.setattr(schedule, "available", lambda: True)
    monkeypatch.setattr(schedule, "_registered_target", lambda name=None: old / EXE)
    monkeypatch.setattr(schedule, "turn_on", lambda: pytest.fail("it was off"))
    assert older_copy.take_over(old) == []


def test_picking_the_folder(pc, monkeypatch):
    old = _old(pc / "somewhere" / "dist")
    client = TestClient(main.app, client=("127.0.0.1", 1))
    picked = lambda path: monkeypatch.setattr(                                  # noqa: E731
        folder_picker, "pick", lambda title, start="": folder_picker.Picked("picked", str(path), ""))
    picked(old.parent)              # the folder above it is close enough
    assert client.post("/api/setup/older/pick", json={}).json()["found"][0]["path"] == str(old)
    picked(pc / "home")
    r = client.post("/api/setup/older/pick", json={})
    assert r.status_code == 400 and "가져올 설정이 없어요" in r.json()["message"]
    assert client.post("/api/setup/older/bring", json={"path": str(pc / "home")}).status_code == 400
