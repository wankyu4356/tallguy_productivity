"""환경 점검: the checks, the page and the live thebell probe."""
import pytest
from fastapi.testclient import TestClient

from app import main
from app.auto import state
from app.config import settings
from app.services import checkup, crawler, watchlist

KEY = "20240305091522" + "1234567" + "C"


@pytest.fixture
def pc(monkeypatch, tmp_path):
    """A tidy PC: folders in tmp, no agent, no watchlist, no run yet."""
    monkeypatch.setattr(settings, "OUTPUT_DIR", tmp_path / "output")
    monkeypatch.setattr(settings, "ARCHIVE_DIR", tmp_path / "archive")
    monkeypatch.setattr(settings, "DELIVERY_DIR", "")
    monkeypatch.setattr(checkup, "env_file", lambda: tmp_path / ".env")
    monkeypatch.setattr(crawler, "cert_agent_running", lambda: False)
    monkeypatch.setattr(watchlist, "summary", lambda: {"loaded": False})
    monkeypatch.setattr(state, "read_status", lambda: {})
    monkeypatch.setattr(checkup, "find_edge", lambda: (tmp_path / "msedge.exe", "120.0.2210.91"))
    for name in ("ANTHROPIC_API_KEY", "THEBELL_ID", "THEBELL_PW", "THEBELL_DEVICE_KEY"):
        monkeypatch.setattr(settings, name, "")
    return tmp_path


def _rows(report: dict) -> dict:
    return {c["key"]: c for g in report["groups"] for c in g["checks"]}


def test_a_bare_setup_says_what_to_fix_first(pc):
    report = checkup.run()
    rows = _rows(report)
    assert [g["name"] for g in report["groups"]] == list(checkup.GROUPS)
    assert rows["claude"]["status"] == "error" and rows["claude"]["href"] == "/setup#step-1"
    assert rows["device"]["status"] == "error" and "ejqpffhrmdls.tbl" in rows["device"]["fix"]
    assert rows["account"]["status"] == "warn"
    assert rows["watchlist"]["status"] == "warn" and rows["watchlist"]["href"] == "/setup#step-4"
    assert rows["edge"]["status"] == "ok" and "120.0.2210.91" in rows["edge"]["detail"]
    assert rows["output"]["status"] == "ok" and rows["archive"]["status"] == "ok"
    assert report["counts"]["error"] == 2 and report["verdict"].startswith("꼭 고쳐야 할 게 2개")
    # The two that leave the PC are offered as buttons, never run on page load.
    assert rows["claude-live"]["action"] == "claude" and rows["thebell-live"]["action"] == "thebell"


def test_a_ready_setup_is_all_green(pc, monkeypatch):
    monkeypatch.setattr(settings, "ANTHROPIC_API_KEY", "sk-ant-test")
    monkeypatch.setattr(settings, "THEBELL_ID", "reader")
    monkeypatch.setattr(settings, "THEBELL_PW", "pw")
    monkeypatch.setattr(settings, "THEBELL_DEVICE_KEY", "%01" + KEY)
    monkeypatch.setattr(watchlist, "summary", lambda: {
        "loaded": True, "imported_at": "2026-12-17T09:00:00",
        "counts": {"companies": 40, "partners": 5, "npl_peers": 4}})
    report = checkup.run()
    rows = _rows(report)
    assert rows["device"]["status"] == "ok" and "2024-03-05" in rows["device"]["detail"]
    assert KEY not in str(report)
    assert rows["account"]["detail"].startswith("아이디 rea")
    assert "회사 40곳" in rows["watchlist"]["detail"]
    assert report["counts"]["error"] == 0 and report["counts"]["warn"] == 0
    assert report["verdict"] == "모두 준비됐어요"


@pytest.mark.parametrize("agent_key, status", [("2024" + "0" * 17 + "C", "ok"),
                                               (crawler.CERT_AGENT_NO_KEY, "warn")])
def test_the_security_program_counts_when_no_file_is_uploaded(pc, monkeypatch, agent_key, status):
    monkeypatch.setattr(crawler, "cert_agent_running", lambda: True)
    monkeypatch.setattr(crawler, "cert_agent_key", lambda: agent_key)
    assert _rows(checkup.run())["device"]["status"] == status


def test_a_folder_that_cannot_be_written_is_an_error(pc, monkeypatch):
    blocked = pc / "file-not-folder"
    blocked.write_text("x")
    monkeypatch.setattr(settings, "DELIVERY_DIR", str(blocked / "sub"))
    rows = _rows(checkup.run())
    assert rows["delivery"]["status"] == "error" and "쓸 수 없어요" in rows["delivery"]["detail"]


def test_a_broken_check_does_not_hide_the_others(pc, monkeypatch):
    def boom():
        raise RuntimeError("nope")
    monkeypatch.setattr(checkup, "_CHECKS", (checkup._claude, boom, checkup._edge))
    rows = _rows(checkup.run())
    assert rows["boom"]["status"] == "warn" and "RuntimeError" in rows["boom"]["detail"]
    assert "claude" in rows and "edge" in rows


def test_the_last_unattended_run_is_shown(pc, monkeypatch):
    monkeypatch.setattr(state, "read_status", lambda: {
        "status": "held", "finished": "2026-12-18T10:31:00+09:00", "reasons": ["선별 기사가 너무 적습니다"]})
    row = _rows(checkup.run())["lastrun"]
    assert row["status"] == "warn" and row["detail"].startswith("2026-12-18 10:31")
    assert row["fix"] == "선별 기사가 너무 적습니다" and row["href"] == "/"


def test_the_page_lists_every_check_and_links_to_the_fix(pc):
    client = TestClient(main.app)
    html = client.get("/check").text
    assert "환경 점검" in html and "꼭 고쳐야 할 게" in html
    assert html.count('class="check-row') == sum(len(g["checks"]) for g in checkup.run()["groups"])
    assert 'href="/setup#step-3"' in html and 'data-live="thebell"' in html
    assert '<a href="/check" class="nav-link is-here"' in html
    # The settings page has the anchors those links point at.
    setup_html = client.get("/setup").text
    assert all(f'id="step-{n}"' in setup_html for n in range(1, 8))


@pytest.mark.parametrize("missing, ok", [([], True), (["pseq"], False)])
def test_the_thebell_probe_reports_a_changed_login_page(monkeypatch, missing, ok):
    monkeypatch.setattr(crawler, "check_login_contract", lambda: missing)
    r = TestClient(main.app).post("/api/check/thebell").json()
    assert r["ok"] is ok and (ok or "pseq" in r["message"])


def test_the_thebell_probe_survives_no_network(monkeypatch):
    def down():
        raise OSError("더벨 로그인 페이지를 불러오지 못했습니다")
    monkeypatch.setattr(crawler, "check_login_contract", down)
    r = TestClient(main.app).post("/api/check/thebell").json()
    assert r["ok"] is False and "접속하지 못했어요" in r["message"]


@pytest.fixture
def on(pc, monkeypatch):
    """Everything filled in and the daily run switched on."""
    from app.auto import schedule
    monkeypatch.setattr(settings, "STATE_DIR", pc / "state")
    for name in ("ANTHROPIC_API_KEY", "THEBELL_ID", "THEBELL_PW"):
        monkeypatch.setattr(settings, name, "x")
    monkeypatch.setattr(schedule, "available", lambda: True)
    monkeypatch.setattr(schedule, "last_result", lambda name=None: 0)
    monkeypatch.setattr(schedule, "_registered_target", lambda name=None: pc)
    schedule._save(enabled=True, armed_at="2026-12-01T09:00:00+09:00", error="")
    return monkeypatch


def _schedule_row():
    return _rows(checkup.run())["schedule"]


def test_the_daily_run_is_reported_as_it_is(on):
    from app.auto import schedule
    row = _schedule_row()
    assert row["status"] == "ok" and row["detail"].startswith("다음 실행: ")
    on.setattr(schedule, "last_result", lambda name=None: 0x80070002)
    assert _schedule_row()["status"] == "warn" and "실행 파일을 찾지 못했어요" in _schedule_row()["detail"]
    schedule._save(error="이 PC의 보안 정책이 작업 등록을 막았어요")
    assert "앱이 직접 시각을 지켜요" in _schedule_row()["detail"]
    on.setattr(settings, "THEBELL_PW", "")
    row = _schedule_row()
    assert row["status"] == "error" and "비밀번호" in row["fix"] and row["href"] == "/setup#step-2"
    schedule._save(enabled=False)
    assert _schedule_row()["status"] == "info" and "스위치를 켜야" in _schedule_row()["fix"]


def test_the_bug_report_says_who_keeps_the_time(on):
    from app.auto import schedule
    from app.services import bug_report
    assert "작업 스케줄러" in bug_report._schedule_words()
    schedule._save(error="막힘")
    assert "앱이 직접 (막힘)" in bug_report._schedule_words()
    schedule._save(enabled=False)
    assert bug_report._schedule_words().startswith("꺼짐")
