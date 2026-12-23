"""버그 신고: the mail the page writes, and what it never lets out."""
import email
from email import policy

import pytest
from fastapi.testclient import TestClient

from app import main
from app.config import settings
from app.services import bug_report

KEY = "20240305091522" + "1234567" + "C"


@pytest.fixture
def secrets(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "ANTHROPIC_API_KEY", "sk-ant-api03-SECRETSECRET-123")
    monkeypatch.setattr(settings, "THEBELL_ID", "reader77")
    monkeypatch.setattr(settings, "THEBELL_PW", "pa55-word!")
    monkeypatch.setattr(settings, "THEBELL_DEVICE_KEY", "%01" + KEY)
    monkeypatch.setattr(settings, "LOG_DIR", tmp_path / "logs")
    monkeypatch.setattr(settings, "STATE_DIR", tmp_path / "state")
    monkeypatch.setattr(settings, "BUG_REPORT_TO", "")
    (tmp_path / "logs").mkdir()
    return tmp_path


def _log(tmp_path, name, lines):
    from datetime import datetime
    (tmp_path / "logs" / f"{name}_{datetime.now():%Y-%m-%d}.log").write_text(
        "\n".join(lines) + "\n", encoding="utf-8")


def test_reports_go_to_the_maintainer_unless_configured(monkeypatch):
    monkeypatch.setattr(settings, "BUG_REPORT_TO", "")
    assert bug_report.recipient() == "@".join(bug_report._MAINTAINER)
    assert bug_report.recipient().endswith("@uamco.co.kr")
    monkeypatch.setattr(settings, "BUG_REPORT_TO", " it-help@example.com ")
    assert bug_report.recipient() == "it-help@example.com"


def test_everything_secret_is_masked(secrets):
    text = (f"login reader77 / pa55-word! key {KEY} stored %01{KEY} \x01{KEY} "
            "api sk-ant-api03-SECRETSECRET-123 other sk-ant-xyz1234567 "
            "https://bob:hunter2@proxy.local/x token=abc123 a.person@corp.co.kr")
    out = bug_report.redact(text)
    for leaked in ("reader77", "pa55-word!", KEY, "SECRETSECRET", "xyz1234567", "hunter2",
                   "abc123", "a.person"):
        assert leaked not in out
    assert "corp.co.kr" in out          # the domain helps; the person stays private


def test_diagnostics_hold_the_useful_parts_and_no_secrets(secrets):
    _log(secrets, "clipper", [
        "2026-12-18 [I] 10:00:00.000 main: 시작",
        "2026-12-18 [W] 10:00:01.000 crawler: 로그인 재시도 reader77 pa55-word!",
        "2026-12-18 [E] 10:00:02.000 llm_classifier: 401 sk-ant-api03-SECRETSECRET-123",
    ])
    short = bug_report.diagnostics()
    for part in ("[앱]", "[환경 점검]", "[마지막 자동 실행]", "[최근 경고·오류]", "버전:"):
        assert part in short
    assert "로그인 재시도" in short and "401" in short and "시작" not in short
    full = bug_report.diagnostics(full=True)
    assert "최근 로그 300줄" in full and "시작" in full
    for text in (short, full):
        assert "reader77" not in text and "pa55-word!" not in text and "SECRETSECRET" not in text


def test_only_recent_problem_lines_are_listed(secrets):
    _log(secrets, "auto", [f"2026-12-18 [W] 10:00:{i:02d}.000 runner: 경고 {i}" for i in range(50)])
    lines = bug_report.recent_problems()
    assert len(lines) == bug_report.PROBLEM_LINES and lines[-1].endswith("경고 49")


def test_the_draft_opens_as_an_unsent_mail_with_the_file(secrets):
    raw = bug_report.eml("검토 화면이 멈춰요", "추천을 누르면 멈춤", "AI 추천")
    msg = email.message_from_bytes(raw, policy=policy.default)
    assert msg["To"] == bug_report.recipient() and msg["X-Unsent"] == "1"
    assert msg["Subject"] == "[News Clipper 버그] 검토 화면이 멈춰요"
    assert msg["From"] is None                    # Outlook fills in the sender
    body = msg.get_body(("plain",)).get_content()
    assert "■ 증상\n검토 화면이 멈춰요" in body and "■ 어디서\nAI 추천" in body and "[환경 점검]" in body
    files = list(msg.iter_attachments())
    assert len(files) == 1 and files[0].get_filename().startswith("clipper-diagnostics-")
    assert "pa55-word!" not in raw.decode("utf-8", "replace")
    plain = bug_report.eml("x", with_diagnostics=False)
    assert not list(email.message_from_bytes(plain, policy=policy.default).iter_attachments())


def test_a_long_summary_is_shortened_in_the_subject():
    s = bug_report.subject("가" * 80)
    assert s.endswith("…") and len(s) < 80


def test_the_page_shows_the_address_and_the_preview(secrets):
    html = TestClient(main.app).get("/report").text
    assert bug_report.recipient() in html and 'id="r-diag-text"' in html
    assert "reader77" not in html and "pa55-word!" not in html and "SECRETSECRET" not in html
    assert 'href="/report" class="nav-link is-here"' in html


def test_the_api_checks_the_form(secrets):
    c = TestClient(main.app, client=("127.0.0.1", 5000))
    assert c.post("/api/report/eml", json={"summary": "  "}).status_code == 400
    assert c.post("/api/report/eml", json={"summary": "x", "where": "엉뚱한 곳"}).status_code == 400
    assert c.post("/api/report/eml", json={"summary": "x" * 301}).status_code == 422
    r = c.post("/api/report/eml", json={"summary": "멈춰요", "where": "AI 추천"})
    assert r.status_code == 200 and r.headers["content-type"].startswith("message/rfc822")


def test_the_outlook_draft_is_for_this_pc_only(secrets, monkeypatch):
    opened = []
    monkeypatch.setattr(bug_report, "open_draft", lambda data: opened.append(data) or True)
    far = TestClient(main.app, client=("10.0.0.9", 5000)).post("/api/report/draft", json={"summary": "x"})
    assert far.status_code == 403 and not opened
    near = TestClient(main.app, client=("127.0.0.1", 5000)).post("/api/report/draft", json={"summary": "x"})
    assert near.json() == {"ok": True, "opened": True} and len(opened) == 1


def test_off_windows_the_draft_is_offered_as_a_file(secrets, monkeypatch):
    monkeypatch.setattr(bug_report.sys, "platform", "linux")
    assert bug_report.open_draft(b"x") is False


def test_on_windows_old_drafts_are_cleared(secrets, monkeypatch):
    started = []
    monkeypatch.setattr(bug_report.sys, "platform", "win32")
    monkeypatch.setattr("os.startfile", lambda p: started.append(p), raising=False)
    folder = secrets / "state" / "bug-reports"
    folder.mkdir(parents=True)
    for i in range(8):
        (folder / f"bug-report-2026010{i}-000000.eml").write_bytes(b"old")
    assert bug_report.open_draft(b"new") is True
    assert len(list(folder.glob("*.eml"))) == 6 and started
