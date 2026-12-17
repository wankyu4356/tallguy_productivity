"""Changes that make a run trustworthy without a person watching: dates across
New Year, pagination, logged-out pages, re-login, the real browser version,
log files and the calendar overrides."""
import logging
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from app.models.schemas import ArticleInfo, ArticleWithContent
from app.services import article_fetcher as af
from app.services import business_day, crawler as cr
from app.services.browser import BrowserManager
from app.utils import logging as applog

KST = ZoneInfo("Asia/Seoul")


# --- year boundary ------------------------------------------------------------
def test_short_date_seen_in_january_belongs_to_last_year():
    jan2 = datetime(2027, 1, 2, 10, 10, tzinfo=KST)
    assert cr._parse_datetime("12-31 09:27", now=jan2) == datetime(2026, 12, 31, 9, 27, tzinfo=KST)
    assert cr._parse_datetime("12.30", now=jan2) == datetime(2026, 12, 30, tzinfo=KST)


def test_short_date_in_the_same_year_is_untouched():
    now = datetime(2026, 12, 17, 10, 10, tzinfo=KST)
    assert cr._parse_datetime("12-17 09:27", now=now).year == 2026
    assert cr._parse_datetime("12-18 00:10", now=now).year == 2026      # clock skew tolerance
    assert cr._parse_datetime("2025.12.31 09:27", now=now).year == 2025  # explicit year wins


# --- pagination -------------------------------------------------------------------
def _art(i, when):
    return ArticleInfo(id=f"a{i}", title=f"t{i}", url=f"u{i}", category="c", published_at=when)


def _crawl(monkeypatch, pages, cap=None):
    it = iter(pages)
    seen = {"clicks": 0}
    monkeypatch.setattr(cr, "_crawl_current_page", lambda d, label: next(it, []))
    monkeypatch.setattr(cr, "_click_next_page", lambda d: seen.__setitem__("clicks", seen["clicks"] + 1) or True)
    if cap:
        monkeypatch.setattr(cr, "MAX_PAGES_PER_SECTION", cap)
    info = {}
    got = cr._crawl_section_sync(None, "Deal", datetime(2026, 12, 16, 10, tzinfo=KST),
                                 datetime(2026, 12, 17, 10, tzinfo=KST), None, info)
    return got, info, seen["clicks"]


NEW = datetime(2026, 12, 17, 8, tzinfo=KST)
OLD = datetime(2026, 12, 15, 8, tzinfo=KST)


def test_one_pinned_old_article_no_longer_ends_the_section(monkeypatch):
    pages = [[_art(1, OLD), _art(2, NEW), _art(3, NEW)],       # old one pinned on top
             [_art(4, NEW), _art(5, OLD)]]                     # the real boundary
    got, info, _ = _crawl(monkeypatch, pages)
    assert [a.id for a in got] == ["a2", "a3", "a4"]
    assert info == {"pages": 2, "truncated": False}


def test_section_stops_once_a_page_ends_on_old_articles(monkeypatch):
    pages = [[_art(1, NEW), _art(2, OLD)], [_art(3, NEW)]]
    got, _, clicks = _crawl(monkeypatch, pages)
    assert [a.id for a in got] == ["a1"] and clicks == 0


def test_hitting_the_page_cap_is_reported(monkeypatch):
    pages = [[_art(i, NEW)] for i in range(10)]
    got, info, _ = _crawl(monkeypatch, pages, cap=3)
    assert len(got) == 3 and info["truncated"] is True


# --- logged-out article pages ---------------------------------------------------------
LOGGED_OUT_BODY = ("코리아세븐이 2분기 연속 영업흑자를 냈다. 이 콘텐츠는 자본시장 미디어 더벨 "
                   "유료회원 전용 입니다. 로그인 해주세요. 아이디 비밀번호")


def test_logged_out_article_body_is_recognised():
    assert af._is_paywalled(LOGGED_OUT_BODY)
    assert not af._is_paywalled("코리아세븐이 2분기 연속 영업흑자를 냈다. 유료 서비스 확대 계획도 밝혔다.")


def test_thebells_article_body_selector_is_tried_first():
    src = Path(af.__file__).read_text(encoding="utf-8")
    assert src.index("'#article_main'") < src.index("'.article_content'")


def _fetch(monkeypatch, behaviour, relogin=None, n=3):
    """behaviour(article, attempt_no) -> ArticleWithContent | Exception"""
    attempts = {}

    def fake(driver, article, out):
        attempts[article.id] = attempts.get(article.id, 0) + 1
        r = behaviour(article, attempts[article.id])
        if isinstance(r, Exception):
            raise r
        return r
    monkeypatch.setattr(af, "_fetch_article_sync", fake)
    arts = [ArticleInfo(id=f"a{i}", title=f"제목{i}", url="u", category="c") for i in range(n)]
    report = {}
    got = af._fetch_articles_sync(None, arts, Path("."), relogin=relogin, report=report)
    return got, report, attempts


def _ok(a):
    return ArticleWithContent(info=a, content="본문", pdf_path=f"{a.id}.pdf")


def test_logged_out_page_triggers_one_relogin_then_the_article_is_fetched(monkeypatch):
    logins = []
    got, report, attempts = _fetch(
        monkeypatch,
        lambda a, n: af.LoginExpired("x") if (a.id == "a1" and n == 1) else _ok(a),
        relogin=lambda d: logins.append(1) or True)
    assert [g.info.id for g in got] == ["a0", "a1", "a2"]
    assert len(logins) == 1 and report["relogins"] == 1 and report["failed"] == []


def test_still_logged_out_after_relogin_is_reported_not_printed_blank(monkeypatch):
    got, report, _ = _fetch(
        monkeypatch, lambda a, n: af.LoginExpired("x") if a.id == "a1" else _ok(a),
        relogin=lambda d: True)
    assert [g.info.id for g in got] == ["a0", "a2"]
    assert report["failed"] == [{"id": "a1", "title": "제목1", "reason": "로그인 필요(유료 화면)"}]


def test_relogins_are_capped(monkeypatch):
    logins = []
    _fetch(monkeypatch, lambda a, n: af.LoginExpired("x") if n == 1 else _ok(a),
           relogin=lambda d: logins.append(1) or True, n=6)
    assert len(logins) == af.MAX_RELOGINS


def test_an_article_without_a_pdf_gets_a_second_try(monkeypatch):
    blank = lambda a: ArticleWithContent(info=a, content="본문", pdf_path="")   # noqa: E731
    got, report, attempts = _fetch(
        monkeypatch, lambda a, n: blank(a) if (a.id == "a0" and n == 1) else _ok(a))
    assert [g.info.id for g in got] == ["a0", "a1", "a2"]      # original order kept
    assert attempts["a0"] == 2 and report["failed"] == []


def test_an_article_that_never_prints_is_listed_as_missing(monkeypatch):
    got, report, _ = _fetch(
        monkeypatch,
        lambda a, n: ArticleWithContent(info=a, pdf_path="") if a.id == "a2" else _ok(a))
    assert len(got) == 2 and report["failed"][0]["reason"] == "PDF 생성 실패"


def test_browser_death_marks_everything_left_as_missing(monkeypatch):
    from selenium.common.exceptions import InvalidSessionIdException
    got, report, _ = _fetch(
        monkeypatch, lambda a, n: InvalidSessionIdException("gone") if a.id == "a1" else _ok(a))
    assert [g.info.id for g in got] == ["a0"] and report["session_died"]
    assert [f["id"] for f in report["failed"]] == ["a1", "a2"]


# --- login bookkeeping -------------------------------------------------------------------
def test_unattended_login_does_not_wait_for_a_person(monkeypatch):
    monkeypatch.setattr(cr, "grant_thebell_permissions", lambda d: True)
    monkeypatch.setattr(cr, "_auto_login_sync", lambda d, p=None: False)
    monkeypatch.setattr(cr, "_manual_login_sync",
                        lambda *a, **k: pytest.fail("must not wait for manual login"))
    assert cr._login_sync(None, None, unattended=True) is False


def test_login_contract_names_what_disappeared(monkeypatch):
    page = " ".join(cr.LOGIN_CONTRACT).replace("CERTTEXT", "")
    monkeypatch.setattr(cr, "_http_get", lambda url, cookie, ua="": page)
    assert cr.check_login_contract() == ["CERTTEXT"]
    monkeypatch.setattr(cr, "_http_get", lambda url, cookie, ua="": None)
    with pytest.raises(OSError):
        cr.check_login_contract()


# --- browser identity ----------------------------------------------------------------------
def test_headless_user_agent_carries_the_installed_edge_version():
    bm = BrowserManager()
    assert bm._user_agent_arg() is None                        # unknown version: no guess
    bm._edge_version = "159.0.3856.59"
    ua = bm._user_agent_arg()
    assert "Chrome/159.0.0.0" in ua and "Edg/159.0.0.0" in ua and "Headless" not in ua


def test_no_user_agent_is_hard_coded_any_more():
    src = Path(cr.__file__).with_name("browser.py").read_text(encoding="utf-8")
    assert "Edg/131" not in src and "Chrome/131" not in src


def test_http_requests_reuse_the_browsers_user_agent():
    driver = SimpleNamespace(execute_script=lambda js: "Mozilla/5.0 HeadlessChrome/159.0.0.0 Edg/159.0.0.0")
    assert cr._browser_ua(driver) == "Mozilla/5.0 Chrome/159.0.0.0 Edg/159.0.0.0"
    broken = SimpleNamespace(execute_script=lambda js: (_ for _ in ()).throw(RuntimeError()))
    assert cr._browser_ua(broken) == cr._UA


# --- log file ---------------------------------------------------------------------------------
def test_logs_are_written_to_a_dated_file_and_old_ones_pruned(tmp_path):
    import os, time
    old = tmp_path / "clipper_2020-01-01.log"
    old.write_text("x")
    os.utime(old, (time.time() - 90 * 86400,) * 2)
    root = logging.getLogger()
    saved = root.handlers[:]
    try:
        applog.setup_logging("INFO", log_dir=tmp_path, keep_days=30, name="auto")
        logging.getLogger("app.test").info("무인 실행 기록")
        for h in root.handlers:
            h.flush()
        files = list(tmp_path.glob("auto_*.log"))
        assert len(files) == 1 and "무인 실행 기록" in files[0].read_text(encoding="utf-8")
        assert files[0].read_text(encoding="utf-8")[:4].isdigit()      # line starts with the date
        assert not old.exists()
    finally:
        for h in root.handlers:
            h.close()
        root.handlers[:] = saved


# --- calendar overrides -------------------------------------------------------------------------
def test_extra_holidays_and_workdays_override_the_calendar(monkeypatch):
    from app.config import settings
    thursday = datetime(2026, 12, 17, 10, tzinfo=KST)
    saturday = datetime(2026, 12, 19, 10, tzinfo=KST)
    assert business_day.is_business_day(thursday) and not business_day.is_business_day(saturday)
    monkeypatch.setattr(settings, "EXTRA_HOLIDAYS", "2026-12-17, 2026-12-31")
    monkeypatch.setattr(settings, "EXTRA_WORKDAYS", "2026-12-19")
    assert not business_day.is_business_day(thursday) and business_day.is_business_day(saturday)
