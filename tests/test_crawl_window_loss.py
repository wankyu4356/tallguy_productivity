"""A browser window closed mid-run must not cost the articles already read.

The section loop is driven with a fake browser: navigation and page parsing
are stubbed, so the tests are about what happens *around* them — the window
going away, finding another one, opening the browser again, and keeping what
was collected when none of that works.
"""
import asyncio
from datetime import datetime
from types import SimpleNamespace

import pytest
from selenium.common.exceptions import (
    InvalidSessionIdException, NoSuchWindowException, TimeoutException, WebDriverException,
)

from app.models.schemas import ArticleInfo, ArticleWithContent
from app.services import article_fetcher, crawler

D_FROM, D_TO = datetime(2026, 12, 17), datetime(2026, 12, 18)
PLAN = [("Deal - M&A", "0103"), ("Industry - 제조", "0402"),
        ("Industry - 에너지", "0403"), ("Industry - 운송", "0404")]
THEBELL = "https://www.thebell.co.kr/free/content/NewsList.asp"


class FakeDriver:
    """Windows by handle; a closed window or a dead browser fails like Edge does."""

    def __init__(self, windows=None, name="first"):
        self.windows = dict(windows or {"main": THEBELL})
        self.current = next(iter(self.windows))
        self.alive = True
        self.name = name
        self.switch_to = SimpleNamespace(window=self._switch, new_window=self._new)

    def _check(self):
        if not self.alive:
            raise InvalidSessionIdException("invalid session id")
        if self.current not in self.windows:
            raise NoSuchWindowException("no such window: target window already closed")

    @property
    def current_url(self):
        self._check()
        return self.windows[self.current]

    @property
    def window_handles(self):
        if not self.alive:
            raise InvalidSessionIdException("invalid session id")
        return list(self.windows)

    def _switch(self, handle):
        if not self.alive:
            raise InvalidSessionIdException("invalid session id")
        if handle not in self.windows:
            raise NoSuchWindowException("no such window")
        self.current = handle

    def _new(self, kind):
        self._check()           # like ChromeDriver: needs a live window to open from
        handle = f"tab{len(self.windows)}"
        self.windows[handle] = "about:blank"
        self.current = handle

    def close_window(self):
        del self.windows[self.current]

    def quit(self):
        self.alive = False


def _articles(label, n):
    return [ArticleInfo(id=f"{label}-{i}", title=f"{label} 기사 {i}", url=f"{THEBELL}?k={label}{i}",
                        category=label) for i in range(n)]


@pytest.fixture
def site(monkeypatch):
    """Stub the page work. `site.trouble[label]` runs once, on that list's
    first read, before it fails with NoSuchWindowException."""
    s = SimpleNamespace(reads=[], trouble={}, details=[])

    def navigate(driver, code):
        driver._check()
        driver.windows[driver.current] = f"{THEBELL}?code={code}"
        return True

    def read(driver, label, date_from, date_to, on_progress=None, info=None):
        s.reads.append((label, driver.name))
        hit = s.trouble.pop(label, None)
        if hit:
            hit(driver)
            raise NoSuchWindowException("no such window: target window already closed")
        return _articles(label, 3)

    monkeypatch.setattr(crawler, "_navigate_to_section", navigate)
    monkeypatch.setattr(crawler, "_crawl_section_sync", read)
    monkeypatch.setattr(crawler, "_fetch_article_details",
                        lambda driver, arts, on_progress=None, use_browser=True:
                        s.details.append(use_browser))
    return s


def _run(ctx, report, relogin=None, said=None):
    return asyncio.run(crawler.crawl_all_categories(
        ctx, D_FROM, D_TO, (said.append if said is not None else None), report,
        plan=PLAN, relogin=relogin))


def test_a_closed_window_moves_to_another_and_rereads_that_list(site):
    driver = FakeDriver({"main": THEBELL, "popup": THEBELL + "?popup"})
    ctx = SimpleNamespace(driver=driver)
    site.trouble["Industry - 에너지"] = FakeDriver.close_window
    report: dict = {}
    got = _run(ctx, report)

    assert len(got) == 12                                   # nothing lost, nothing missing
    assert [r[0] for r in site.reads].count("Industry - 에너지") == 2
    assert report["failed"] == [] and not report["browser_lost"] and not report["crashed"]
    assert driver.current == "popup"


def test_when_only_edges_own_window_survives_a_proper_tab_is_opened(site):
    driver = FakeDriver({"main": THEBELL, "ntp": "https://ntp.msn.com/edge/ntp?prerender=1"})
    ctx = SimpleNamespace(driver=driver)
    site.trouble["Industry - 제조"] = FakeDriver.close_window
    got = _run(ctx, {})
    assert len(got) == 12
    assert driver.current.startswith("tab")                # not the hidden prerender


def test_a_dead_browser_keeps_what_was_read_and_names_what_was_not(site):
    """The reported case: 5 lists read, the window closed in 에너지 — the run
    used to end with 0 articles."""
    ctx = SimpleNamespace(driver=FakeDriver())
    site.trouble["Industry - 에너지"] = FakeDriver.quit
    report: dict = {}
    said: list[str] = []
    got = _run(ctx, report, said=said)

    assert {a.category for a in got} == {"Deal - M&A", "Industry - 제조"}
    assert len(got) == 6
    assert report["failed"] == ["Industry - 에너지", "Industry - 운송"]
    assert report["browser_lost"] and not report["crashed"]
    assert site.details == [False]                         # no browser pass on a dead browser
    assert any("앞서 모은 기사 6개" in m for m in said)


def test_a_dead_browser_is_opened_again_once_and_the_crawl_carries_on(site):
    first, second = FakeDriver(name="first"), FakeDriver(name="second")
    logins = []

    class Ctx:
        driver = first

        def reopen_sync(self):
            self.driver.quit()
            self.driver = second
            return True

    ctx = Ctx()
    site.trouble["Industry - 에너지"] = FakeDriver.quit
    report: dict = {}
    got = _run(ctx, report, relogin=lambda d: logins.append(d.name) or True)

    assert len(got) == 12
    assert logins == ["second"]
    assert site.reads[-2:] == [("Industry - 에너지", "second"), ("Industry - 운송", "second")]
    assert report["reopened"] and not report["browser_lost"] and report["failed"] == []


def test_reopening_happens_only_once(site):
    drivers = [FakeDriver(name="second"), FakeDriver(name="third")]

    class Ctx:
        driver = FakeDriver(name="first")

        def reopen_sync(self):
            self.driver = drivers.pop(0)
            return True

    site.trouble["Industry - 제조"] = FakeDriver.quit
    site.trouble["Industry - 운송"] = FakeDriver.quit
    report: dict = {}
    got = _run(Ctx(), report, relogin=lambda d: True)
    assert len(drivers) == 1                               # the third was never asked for
    assert report["failed"] == ["Industry - 운송"] and report["browser_lost"]
    assert len(got) == 9


def test_a_failed_login_in_the_new_window_still_keeps_the_articles(site):
    class Ctx:
        driver = FakeDriver()

        def reopen_sync(self):
            self.driver = FakeDriver(name="second")
            return True

    site.trouble["Industry - 제조"] = FakeDriver.quit
    report: dict = {}
    got = _run(Ctx(), report, relogin=lambda d: False)
    assert len(got) == 3 and report["browser_lost"]
    assert report["failed"] == ["Industry - 제조", "Industry - 에너지", "Industry - 운송"]


def test_an_unexpected_failure_after_the_lists_still_returns_them(site):
    ctx = SimpleNamespace(driver=FakeDriver())

    def progress(msg):
        if msg.startswith("전체 크롤링 완료"):
            raise RuntimeError("boom")

    report: dict = {}
    got = asyncio.run(crawler.crawl_all_categories(ctx, D_FROM, D_TO, progress, report, plan=PLAN))
    assert len(got) == 12
    assert report["crashed"] and report["failed"] == []


def test_a_list_cut_short_by_a_closed_window_is_read_again(monkeypatch, site):
    """A page turn into a closed window looks like the last page; the loop
    checks the window afterwards instead of trusting the short list."""
    driver = FakeDriver({"main": THEBELL, "popup": THEBELL})
    calls = []

    def read(driver_, label, *a, **k):
        calls.append(label)
        if label == "Deal - M&A" and calls.count(label) == 1:
            driver_.close_window()          # closed during the page turn, no error raised
            return _articles(label, 1)
        return _articles(label, 3)

    monkeypatch.setattr(crawler, "_crawl_section_sync", read)
    got = _run(SimpleNamespace(driver=driver), {})
    assert calls.count("Deal - M&A") == 2 and len(got) == 12


# --- the pieces ---------------------------------------------------------------------

def test_window_gone_tells_a_closed_window_from_a_slow_page():
    assert crawler.window_gone(NoSuchWindowException("x"))
    assert crawler.window_gone(InvalidSessionIdException("x"))
    assert crawler.window_gone(WebDriverException(
        "unknown error: cannot determine loading status\nfrom disconnected: not connected to DevTools"))
    assert crawler.window_gone(ConnectionRefusedError("[WinError 10061] connection refused"))
    assert not crawler.window_gone(TimeoutException("timeout: Timed out receiving message from renderer"))
    assert not crawler.window_gone(RuntimeError("element not found"))


def test_navigation_passes_a_closed_window_up_instead_of_calling_it_slow():
    class Gone(FakeDriver):
        def get(self, url):
            raise NoSuchWindowException("no such window: target window already closed")

    with pytest.raises(NoSuchWindowException):
        crawler._navigate_to_section(Gone(), "0403")


def test_recover_window_reports_a_dead_browser():
    d = FakeDriver()
    d.quit()
    assert crawler.recover_window(d) is False


def test_reopen_swaps_the_driver_and_keeps_the_old_one_if_it_cannot():
    from app.services.browser import SeleniumContext

    old = FakeDriver(name="old")
    ctx = SeleniumContext(old, reopen=lambda: FakeDriver(name="new"))
    assert ctx.reopen_sync() is True and ctx.driver.name == "new" and not old.alive
    assert SeleniumContext(FakeDriver()).reopen_sync() is False

    def broken():
        raise RuntimeError("user data directory is already in use")

    keep = FakeDriver(name="keep")
    ctx = SeleniumContext(keep, reopen=broken)
    with pytest.raises(RuntimeError):
        ctx.reopen_sync()
    assert ctx.driver is keep                              # close() still has something to quit


# --- the PDF pass ---------------------------------------------------------------------

def test_the_pdf_pass_carries_on_in_a_new_tab_after_a_closed_window(monkeypatch, tmp_path):
    driver = FakeDriver({"main": THEBELL, "ntp": "about:blank"})
    arts = _articles("기사", 3)
    first_try = {"기사-1"}

    def fetch(driver_, article, out_dir):
        driver_._check()
        if article.id in first_try:
            first_try.discard(article.id)
            driver_.close_window()
            raise NoSuchWindowException("no such window: target window already closed")
        return ArticleWithContent(info=article, pdf_path=str(tmp_path / f"{article.id}.pdf"))

    monkeypatch.setattr(article_fetcher, "_fetch_article_sync", fetch)
    report: dict = {}
    got = article_fetcher._fetch_articles_sync(driver, arts, tmp_path, report=report)
    assert [r.info.id for r in got] == ["기사-0", "기사-1", "기사-2"]
    assert not report["session_died"] and report["failed"] == []


def test_the_pdf_pass_stops_cleanly_when_the_browser_is_gone(monkeypatch, tmp_path):
    driver = FakeDriver()
    arts = _articles("기사", 3)

    def fetch(driver_, article, out_dir):
        if article.id == "기사-1":
            driver_.quit()
        driver_._check()
        return ArticleWithContent(info=article, pdf_path=str(tmp_path / f"{article.id}.pdf"))

    monkeypatch.setattr(article_fetcher, "_fetch_article_sync", fetch)
    report: dict = {}
    got = article_fetcher._fetch_articles_sync(driver, arts, tmp_path, report=report)
    assert [r.info.id for r in got] == ["기사-0"]
    assert report["session_died"]
    assert [f["reason"] for f in report["failed"]] == ["브라우저 종료", "브라우저 종료"]


def test_the_app_fetches_the_rest_in_a_reopened_browser(monkeypatch, tmp_path):
    from app.routers import clipper

    arts = _articles("기사", 4)
    got = [ArticleWithContent(info=arts[2], pdf_path="c.pdf")]
    asked = {}

    async def fetch_articles(ctx, rest, pdfs_dir, on_progress, on_step=None, relogin=None, report=None):
        asked["ids"] = [a.id for a in rest]
        asked["driver"] = ctx.driver.name
        return [ArticleWithContent(info=a, pdf_path=f"{a.id}.pdf") for a in rest]

    monkeypatch.setattr(article_fetcher, "fetch_articles", fetch_articles)

    class Ctx:
        driver = FakeDriver(name="first")

        def reopen_sync(self):
            self.driver = FakeDriver(name="second")
            return True

    session = SimpleNamespace(progress=SimpleNamespace(phase="fetch", started_at=0, label="",
                                                       current=0, total=0, detail=""))
    said: list[str] = []
    out = asyncio.run(clipper._fetch_rest_in_new_browser(
        Ctx(), arts, got, tmp_path, said.append, None, lambda d: True, session))
    assert asked == {"ids": ["기사-0", "기사-1", "기사-3"], "driver": "second"}
    assert [r.info.id for r in out] == ["기사-0", "기사-1", "기사-2", "기사-3"]

    # The login in the new window fails: what was already saved is the answer.
    out = asyncio.run(clipper._fetch_rest_in_new_browser(
        Ctx(), arts, got, tmp_path, said.append, None, lambda d: False, session))
    assert [r.info.id for r in out] == ["기사-2"]


# --- unattended runs ----------------------------------------------------------------

def test_the_unattended_retry_gets_a_new_browser_after_losing_it(monkeypatch):
    from app.auto import runner

    calls = []

    class Browser:
        async def close(self):
            calls.append("close")

        async def ensure(self):
            calls.append("ensure")

    reports = [{"failed": ["Industry - 운송"], "browser_lost": True}, {"failed": []}]

    async def crawl(browser, d_from, d_to, report):
        calls.append("crawl")
        report.update(reports.pop(0))
        return _articles("x", 2 if report["failed"] else 4)

    monkeypatch.setattr(runner, "CRAWL_RETRY_WAIT", 0)
    monkeypatch.setattr(runner, "_do_crawl", crawl)
    arts, rep = asyncio.run(runner._crawl_with_retry(SimpleNamespace(browser=Browser()), D_FROM, D_TO))
    assert calls == ["crawl", "close", "ensure", "crawl"]
    assert len(arts) == 4 and rep["failed"] == []


def test_the_unattended_retry_keeps_the_first_pass_if_the_browser_will_not_come_back(monkeypatch):
    from app.auto import runner

    class Browser:
        async def close(self):
            pass

        async def ensure(self):
            raise runner.LoginFailed("로그인 실패")

    async def crawl(browser, d_from, d_to, report):
        report.update(failed=["Industry - 운송"], browser_lost=True)
        return _articles("x", 2)

    monkeypatch.setattr(runner, "CRAWL_RETRY_WAIT", 0)
    monkeypatch.setattr(runner, "_do_crawl", crawl)
    arts, rep = asyncio.run(runner._crawl_with_retry(SimpleNamespace(browser=Browser()), D_FROM, D_TO))
    assert len(arts) == 2 and rep["browser_lost"]


def test_a_closed_tab_that_first_shows_an_empty_url_is_still_recovered(monkeypatch, site):
    """Seen with real Edge: right after the tab closed, the next URL read came
    back empty instead of failing, and the list was given up (AttributeError)."""

    class Blank(FakeDriver):
        blank_once = False

        @property
        def current_url(self):
            if self.blank_once:
                self.blank_once = False
                return None
            return super().current_url

    driver = Blank({"main": THEBELL, "popup": THEBELL})
    calls = []

    def read(driver_, label, *a, **k):
        calls.append(label)
        if label == "Industry - 에너지" and calls.count(label) == 1:
            driver_.close_window()
            driver_.blank_once = True
            driver_.current_url.lower()      # what _crawl_current_page does first
        return _articles(label, 3)

    monkeypatch.setattr(crawler, "_crawl_section_sync", read)
    report: dict = {}
    got = _run(SimpleNamespace(driver=driver), report)
    assert calls.count("Industry - 에너지") == 2
    assert len(got) == 12 and report["failed"] == []


def test_a_page_error_in_a_live_window_is_not_mistaken_for_a_closed_one(monkeypatch, site):
    def read(driver_, label, *a, **k):
        if label == "Industry - 제조":
            raise ValueError("unexpected markup")
        return _articles(label, 3)

    monkeypatch.setattr(crawler, "_crawl_section_sync", read)
    report: dict = {}
    got = _run(SimpleNamespace(driver=FakeDriver()), report)
    assert report["failed"] == ["Industry - 제조"] and len(got) == 9


# --- the 운송 list (Code=0404) is not a 404 page ---------------------------------

class _Page:
    def __init__(self, url, title="더벨 - 뉴스 목록", source="<html><head></head>", body="기사 목록 " * 20):
        self.current_url, self.title, self.page_source, self._body = url, title, source, body

    def find_element(self, *_):
        return SimpleNamespace(text=self._body)


@pytest.mark.parametrize("page, is_error", [
    (_Page("https://www.thebell.co.kr/front/NewsList.asp?Code=0404"), False),
    (_Page("https://www.thebell.co.kr/front/NewsList.asp?Code=0403",
           source="<script src='/js/app.3fa404c1.js?v=20240404'></script>"), False),
    (_Page("https://www.thebell.co.kr/free/content/newsview.asp?key=202612171404310"), False),
    (_Page("https://www.thebell.co.kr/404.html", title="404 Not Found"), True),
    (_Page("https://www.thebell.co.kr/x", title="404"), True),
    (_Page("https://www.thebell.co.kr/x", source="<p>요청하신 페이지를 찾을 수 없습니다</p>"), True),
    (_Page("https://www.thebell.co.kr/front/NewsList.asp?Code=0402", body=""), True),
])
def test_error_page_check(page, is_error):
    assert crawler._is_error_page(page) is is_error
