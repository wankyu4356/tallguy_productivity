"""Settings step 6: how many articles AI picks, what a day costs, and the folder window."""
import json
import subprocess
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app import main
from app.auto import gates
from app.config import Settings, settings
from app.routers import setup as setup_router
from app.services import cost_estimate, folder_picker


@pytest.fixture
def env(monkeypatch, tmp_path):
    saved = {name: getattr(settings, name) for name in Settings.model_fields}
    path = tmp_path / ".env"
    monkeypatch.setattr(setup_router, "env_file", lambda: path)
    monkeypatch.setattr(settings, "ARCHIVE_DIR", tmp_path / "archive")
    yield path
    for name, value in saved.items():
        object.__setattr__(settings, name, value)


def local_client():
    return TestClient(main.app, client=("127.0.0.1", 50123))


# --- AI 추천 기사 수 -----------------------------------------------------------

def test_the_count_is_saved_and_zero_means_ai_decides(env):
    c = local_client()
    assert c.post("/api/setup", json={"AUTO_MAX_COUNT": 60}).json()["ok"]
    assert "AUTO_MAX_COUNT=60" in env.read_text(encoding="utf-8")
    assert settings.AUTO_MAX_COUNT == 60
    assert c.post("/api/setup", json={"AUTO_MAX_COUNT": 0}).json()["ok"]
    assert settings.AUTO_MAX_COUNT == 0


@pytest.mark.parametrize("n", [1, 4, 151, 1000, -3])
def test_a_count_out_of_range_is_refused(env, n):
    r = local_client().post("/api/setup", json={"AUTO_MAX_COUNT": n})
    assert r.status_code == 400 and "5~150" in r.json()["message"]


def test_leaving_the_count_off_the_form_keeps_it(env):
    c = local_client()
    c.post("/api/setup", json={"AUTO_MAX_COUNT": 70})
    c.post("/api/setup", json={"AUTO_RUN_TIME": "09:30"})
    assert settings.AUTO_MAX_COUNT == 70 and settings.AUTO_RUN_TIME == "09:30"


def test_the_settings_page_shows_the_count_and_the_estimate(env, monkeypatch):
    monkeypatch.setattr(settings, "AUTO_MAX_COUNT", 55)
    monkeypatch.setattr(settings, "ONBOARDED", True)
    monkeypatch.setattr(settings, "ANTHROPIC_API_KEY", "sk-test")
    html = local_client().get("/setup").text
    assert 'id="count-value"' in html and 'value="55"' in html
    assert 'name="count-mode" value="fixed" checked' in html
    assert 'id="cost-main"' in html and "한 달" in html
    # every model card says what it costs
    assert html.count('class="choice-cost" data-cost-for="claude-') == 4


def test_a_chosen_count_widens_the_selection_gate(monkeypatch):
    monkeypatch.setattr(settings, "AUTO_MAX_COUNT", 0)
    assert gates.recommend_gates([], ["a"] * 100)[1].ok is False
    monkeypatch.setattr(settings, "AUTO_MAX_COUNT", 100)
    g = gates.recommend_gates([], ["a"] * 120)[1]
    assert g.ok and "5~150" in g.detail


# --- cost estimate -----------------------------------------------------------

def test_estimates_follow_model_prices(env, monkeypatch):
    monkeypatch.setattr(settings, "RECOMMEND_MODEL", "")
    monkeypatch.setattr(settings, "LLM_USE_BATCH", False)
    o = cost_estimate.overview(0, "claude-sonnet-5-5")
    m = o["models"]
    assert m["claude-opus-5-5"]["run_usd"] == pytest.approx(2 * m["claude-sonnet-5-5"]["run_usd"], rel=1e-3)
    assert m["claude-haiku-5-5"]["run_usd"] < m["claude-sonnet-5-5"]["run_usd"] / 10
    s = m["claude-sonnet-5-5"]
    assert s["month_krw"] == pytest.approx(s["day_krw"] * 21, abs=21)
    assert o["current"]["id"] == "claude-sonnet-5-5" and o["runs"] == 0
    # a plausible order of magnitude for a weekday of clipping
    assert 0.1 < s["run_usd"] < 2.0


def test_more_picks_cost_more_and_batches_halve_the_triage(env, monkeypatch):
    monkeypatch.setattr(settings, "RECOMMEND_MODEL", "")
    few = cost_estimate.overview(20)["models"]["claude-sonnet-5-5"]["run_usd"]
    many = cost_estimate.overview(120)["models"]["claude-sonnet-5-5"]["run_usd"]
    assert many > few
    monkeypatch.setattr(settings, "LLM_USE_BATCH", False)
    full = cost_estimate.overview(40)["models"]["claude-sonnet-5-5"]["run_usd"]
    monkeypatch.setattr(settings, "LLM_USE_BATCH", True)
    assert cost_estimate.overview(40)["models"]["claude-sonnet-5-5"]["run_usd"] < full


def test_an_unknown_model_says_so(env):
    o = cost_estimate.overview(0, "claude-someday-9")
    assert o["current"]["known"] is False and o["current"]["text"] == "단가 정보 없음"


def _report(root, day, crawled, selected, tin, tout):
    d = root / day
    d.mkdir(parents=True)
    usage = {"total_tokens": tin + tout, "stages": {
        "recommend": {"input": tin // 2, "output": tout // 2, "cache_read": 0, "cache_write": 0},
        "classify": {"input": 0, "output": tout - tout // 2, "cache_read": 0, "cache_write": tin - tin // 2}}}
    (d / "run_report.json").write_text(json.dumps(
        {"counts": {"crawled": crawled, "selected": selected}, "usage": usage}), encoding="utf-8")


def test_archived_runs_set_the_volume_and_scale(env, monkeypatch):
    root = settings.ARCHIVE_DIR
    s = cost_estimate.shape()
    base = cost_estimate.run_tokens(300, 50, s)
    for i, day in enumerate(["2026-12-14", "2026-12-15", "2026-12-16"]):
        _report(root, day, 300, 50, round(base.input * 2), round(base.output * 0.5))
    v = cost_estimate.volume()
    assert (v.crawled, v.selected, v.runs) == (300, 50, 3)
    assert v.scale_in == pytest.approx(2.0, rel=0.01) and v.scale_out == pytest.approx(0.5, rel=0.01)
    assert cost_estimate.volume(80).selected == 80          # a chosen count wins
    assert "최근 자동 실행 3회" in cost_estimate.overview(0)["basis"]


def test_a_damaged_report_is_skipped(env):
    d = settings.ARCHIVE_DIR / "2026-12-17"
    d.mkdir(parents=True)
    (d / "run_report.json").write_text("{not json", encoding="utf-8")
    assert cost_estimate.volume().runs == 0


@pytest.mark.parametrize("krw,text", [(5, "10원 미만"), (31.4, "약 30원"), (642, "약 640원"),
                                      (4_449, "약 4,400원"), (13_160, "약 1.3만원"), (20_000, "약 2만원")])
def test_won(krw, text):
    assert cost_estimate.won(krw) == text


def test_the_cost_api_follows_the_form(env):
    c = local_client()
    data = c.get("/api/setup/cost", params={"count": 60, "model": "claude-opus-5-5"}).json()
    assert data["ok"] and data["selected"] == 60 and data["current"]["id"] == "claude-opus-5-5"
    # a malformed model is ignored rather than echoed back
    assert c.get("/api/setup/cost", params={"model": "<b>x</b>"}).json()["current"]["id"] == settings.CLAUDE_MODEL


def test_cost_estimate_never_breaks_on_a_broken_prompt(env, monkeypatch):
    from app.services import prompts
    monkeypatch.setattr(prompts, "recommend_system_prompt", lambda toc: 1 / 0)
    assert cost_estimate.shape().triage_system > 0


# --- folder window -----------------------------------------------------------

def test_the_script_has_nothing_the_command_line_could_mangle():
    assert '"' not in folder_picker.SCRIPT and "\\" not in folder_picker.SCRIPT
    assert "$env:CLIPPER_PICK_START" in folder_picker.SCRIPT


@pytest.mark.parametrize("out,expected", [
    (b"OK:" + __import__("base64").b64encode("S:\\클리핑\\일간".encode()), "S:\\클리핑\\일간"),
    (b"CANCEL", ""),
    (b"\r\nOK:" + __import__("base64").b64encode(b"C:\\clips") + b"\r\n", "C:\\clips"),
    (b"", None), (b"garbage", None), (b"OK:@@@", None),
])
def test_reading_the_dialog_output(out, expected):
    assert folder_picker.read_output(out) == expected


def test_off_windows_the_page_types_the_path(monkeypatch):
    monkeypatch.setattr(folder_picker.sys, "platform", "linux")
    assert folder_picker.pick("t").status == "unsupported"


def test_the_dialog_runs_with_data_in_the_environment_only(monkeypatch):
    seen = {}

    def fake_run(cmd, **kw):
        seen["cmd"], seen["env"] = cmd, kw["env"]
        return SimpleNamespace(stdout=b"OK:" + __import__("base64").b64encode("D:\\보고서".encode()),
                               stderr=b"", returncode=0)
    monkeypatch.setattr(folder_picker.sys, "platform", "win32")
    monkeypatch.setattr(folder_picker.subprocess, "run", fake_run)
    r = folder_picker.pick("제목", "C:\\시작 $(rm -rf)")
    assert r == folder_picker.Picked("picked", "D:\\보고서")
    assert seen["cmd"][-1] == folder_picker.SCRIPT          # the script never carries the data
    assert seen["env"]["CLIPPER_PICK_START"] == "C:\\시작 $(rm -rf)"
    assert seen["env"]["CLIPPER_PICK_TITLE"] == "제목"


def test_a_second_click_while_the_window_is_open_waits(monkeypatch):
    monkeypatch.setattr(folder_picker.sys, "platform", "win32")
    assert folder_picker._lock.acquire(blocking=False)
    try:
        assert folder_picker.pick("t").status == "busy"
    finally:
        folder_picker._lock.release()


@pytest.mark.parametrize("exc,status", [(subprocess.TimeoutExpired("ps", 1), "cancelled"),
                                        (OSError("no powershell"), "failed")])
def test_dialog_trouble_is_reported_not_raised(monkeypatch, exc, status):
    def boom(*a, **k):
        raise exc
    monkeypatch.setattr(folder_picker.sys, "platform", "win32")
    monkeypatch.setattr(folder_picker.subprocess, "run", boom)
    assert folder_picker.pick("t").status == status
    assert not folder_picker._lock.locked()


def test_the_api_returns_the_folder_and_whether_it_is_writable(env, monkeypatch, tmp_path):
    target = tmp_path / "share"
    monkeypatch.setattr(folder_picker, "pick", lambda title, start="": folder_picker.Picked("picked", str(target)))
    data = local_client().post("/api/setup/pick-folder", json={}).json()
    assert data == {"ok": True, "status": "picked", "path": str(target), "writable": True}
    # picking alone saves nothing
    assert not env.exists() or "DELIVERY_DIR" not in env.read_text(encoding="utf-8")


def test_the_api_passes_cancel_and_failure_through(env, monkeypatch):
    monkeypatch.setattr(folder_picker, "pick", lambda *a, **k: folder_picker.Picked("cancelled"))
    assert local_client().post("/api/setup/pick-folder", json={}).json()["status"] == "cancelled"
    monkeypatch.setattr(folder_picker, "pick", lambda *a, **k: folder_picker.Picked("failed", message="x"))
    r = local_client().post("/api/setup/pick-folder", json={})
    assert r.status_code == 200 and r.json() == {"ok": False, "status": "failed", "message": "x"}


def test_only_this_pc_can_open_the_window(env, monkeypatch):
    monkeypatch.setattr(folder_picker, "pick", lambda *a, **k: pytest.fail("dialog opened for a remote client"))
    r = TestClient(main.app, client=("192.168.0.20", 5000)).post("/api/setup/pick-folder", json={})
    assert r.status_code == 403


def test_the_review_page_starts_from_the_saved_count(monkeypatch):
    from app.models.schemas import ArticleInfo, SessionState, SessionStatus
    from app.routers import clipper
    monkeypatch.setattr(settings, "AUTO_MAX_COUNT", 30)
    from datetime import datetime
    s = SessionState(session_id="t-count", status=SessionStatus.CRAWL_DONE,
                     date_from=datetime(2026, 12, 17, 10), date_to=datetime(2026, 12, 18, 10),
                        articles=[ArticleInfo(id=str(i), title=f"기사 {i}", url=f"https://x/{i}",
                                              category="c", subcategory="s") for i in range(12)])
    monkeypatch.setitem(clipper._get_sessions(), "t-count", s)
    html = local_client().get("/review/t-count").text
    assert 'id="max-count"' in html and 'value="12"' in html      # capped at what was crawled
