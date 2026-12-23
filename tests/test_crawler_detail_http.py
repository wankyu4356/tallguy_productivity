"""Detail extraction over HTTP, and the login flow's window handling.

The crawler used to open every article in the browser just to read its date
and summary; both are in the page HTML, so these cover the parsing and the
fall-through that keeps a blocked page from costing accuracy.
"""
from datetime import datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

KST = ZoneInfo("Asia/Seoul")

import pytest

from app.models.schemas import ArticleInfo
from app.services import crawler as cr


ARTICLE_HTML = """
<!doctype html><html lang="ko"><head><meta charset="utf-8">
<meta name="description" content="리벨리온이 기업공개(IPO)를 앞두고 이사회를 9인 체제로 확대한다. 독립이사 3명을 새로 선임한다.">
<meta property="og:description" content="리벨리온이 기업공개(IPO)를 앞두고 이사회를 9인 체제로 확대한다.">
</head><body>
<div class="info"><span class="date" tooltip="입력 2026-08-12 오후 5:35:56">2026-08-12 17:35:55</span></div>
</body></html>
"""


def _article(**kw):
    base = dict(id="a1", title="t", url="https://www.thebell.co.kr/front/newsview.asp?key=1",
                category="Deal", subcategory="Deal")
    base.update(kw)
    return ArticleInfo(**base)


def test_extracts_date_and_summary():
    date_text, summary = cr._extract_detail(ARTICLE_HTML)
    assert date_text == "2026-08-12 17:35:55"
    assert summary.startswith("리벨리온이 기업공개")
    assert cr._parse_datetime(date_text).year == 2026


def test_summary_entities_are_unescaped():
    page = '<meta name="description" content="법무&middot;기술 분야 독립이사 3명을 새로 선임하면서 체계를 갖춘다.">'
    _, summary = cr._extract_detail(page)
    assert "&middot;" not in summary
    assert "·" in summary


def test_too_short_summary_is_rejected():
    _, summary = cr._extract_detail('<meta name="description" content="짧음">')
    assert summary is None


def test_decode_handles_euckr_and_utf8():
    assert "한글" in cr._decode_page("한글".encode("utf-8"))
    assert "한글" in cr._decode_page("한글".encode("euc-kr"))


def test_http_path_fills_articles_and_reports_leftovers(monkeypatch):
    arts = [_article(id="a1", url="https://x/1"),
            _article(id="a2", url="https://x/2"),
            _article(id="a3", url="https://x/3")]
    # a3's page comes back empty, the way a blocked or changed page would
    pages = {"https://x/1": ARTICLE_HTML, "https://x/2": ARTICLE_HTML, "https://x/3": None}
    monkeypatch.setattr(cr, "_http_get", lambda u, c, ua="": pages[u])
    driver = SimpleNamespace(get_cookies=lambda: [{"name": "s", "value": "1"}])

    leftover = cr._fetch_details_over_http(driver, arts)

    assert [a.id for a in leftover] == ["a3"], "unresolved articles must fall through"
    # _parse_datetime normalises to KST at minute precision
    assert arts[0].published_at == datetime(2026, 8, 12, 17, 35, tzinfo=KST)
    assert arts[1].summary.startswith("리벨리온")
    assert arts[2].published_at is None


def test_http_path_never_overwrites_existing_values(monkeypatch):
    known = datetime(2020, 1, 1, 9, 0, tzinfo=KST)
    a = _article(published_at=known, summary="이미 있는 요약입니다. 덮어쓰면 안 됩니다.")
    monkeypatch.setattr(cr, "_http_get", lambda u, c, ua="": ARTICLE_HTML)
    cr._fetch_details_over_http(SimpleNamespace(get_cookies=lambda: []), [a])

    assert a.published_at == known
    assert a.summary.startswith("이미 있는")


def test_cookie_header_survives_a_broken_driver():
    assert cr._cookie_header(SimpleNamespace(get_cookies=lambda: [])) == ""

    def boom():
        raise RuntimeError("session gone")
    assert cr._cookie_header(SimpleNamespace(get_cookies=boom)) == ""


# --- login: device prompt + window recovery --------------------------------

class _Driver:
    """Minimal Selenium stand-in: a set of windows, one of them focused."""
    def __init__(self, windows: dict[str, str], current: str):
        self.windows = windows           # handle -> body text
        self.current = current
        self.switch_to = SimpleNamespace(window=self._switch)

    def _switch(self, handle):
        if handle not in self.windows:
            raise RuntimeError("no such window")
        self.current = handle

    @property
    def window_handles(self):
        return list(self.windows)

    @property
    def current_url(self):
        if self.current not in self.windows:
            raise RuntimeError("no such window")
        return "https://www.thebell.co.kr/"

    def execute_script(self, *_a, **_k):
        if self.current not in self.windows:
            raise RuntimeError("no such window")
        return self.windows[self.current]


def test_device_prompt_is_recognised():
    d = _Driver({"w": "이 기기를 등록하시겠습니까? [허용] [취소]"}, "w")
    assert cr._looks_like_device_prompt(d)


def test_ordinary_page_is_not_a_device_prompt():
    d = _Driver({"w": "오늘의 주요 뉴스와 시장 동향을 확인하세요"}, "w")
    assert not cr._looks_like_device_prompt(d)


def test_device_prompt_found_in_popup_and_focused():
    d = _Driver({"main": "로그인 페이지입니다",
                 "popup": "이 기기에서 접속을 허용하시겠습니까?"}, "main")
    found = cr._device_prompt_window(d, "main")
    assert found == "popup"
    assert d.current == "popup", "the user's click has to land on the live window"


def test_focus_returns_to_main_when_no_prompt():
    d = _Driver({"main": "로그인", "popup": "광고 배너"}, "main")
    assert cr._device_prompt_window(d, "main") is None
    assert d.current == "main"


def test_closed_window_is_recovered():
    d = _Driver({"main": "로그인 페이지"}, "popup")   # focused on a window that's gone
    cr._ensure_live_window(d)
    assert d.current == "main"


def test_login_check_survives_a_dead_window():
    d = _Driver({}, "gone")
    assert cr._check_logged_in(d, quiet=True) is False


# --- thebell's own "login blocked" dialog ----------------------------------

BLOCKED_HTML = (
    "로그인에 문제가 발생했습니다. 아래 두 가지 장애요인을 확인해주세요. "
    "1. 권한설정 문제 - 브라우저 또는 PC 권한설정 문제(권한 차단)로 로그인이 제한된 경우 "
    "2. 보안프로그램 설치 문제 - 보안프로그램이 설치되지 않았거나 실행되지 않는 경우 확인"
)


def test_blocked_dialog_is_recognised(monkeypatch):
    monkeypatch.setattr(cr, "cert_agent_running", lambda: False)
    assert cr._login_blocked_notice(_Driver({"w": BLOCKED_HTML}, "w")) is not None


def test_blocked_dialog_not_reported_on_a_normal_page():
    assert cr._login_blocked_notice(_Driver({"w": "오늘의 주요 뉴스"}, "w")) is None


def test_blocked_dialog_survives_a_dead_window():
    assert cr._login_blocked_notice(_Driver({}, "gone")) is None


# --- the security program's agent (thebellCertSetup.exe) --------------------
#
# Service "thebellCertification", HTTP on 127.0.0.1:9999 (decoded from the
# agent's request handler):
#   /INSTALL     -> "INSTALLED"
#   /GETCERTKEY  -> the stored key, or "NOFOUND" on a PC never registered

def test_agent_running_only_on_the_exact_reply(monkeypatch):
    monkeypatch.setattr(cr, "_cert_agent_get", lambda p: "INSTALLED")
    assert cr.cert_agent_running() is True

    monkeypatch.setattr(cr, "_cert_agent_get", lambda p: "NOTINSTALLED")
    assert cr.cert_agent_running() is False


def test_agent_absent_is_false_not_an_error(monkeypatch):
    monkeypatch.setattr(cr, "_cert_agent_get", lambda p: None)
    assert cr.cert_agent_running() is False
    assert cr.cert_agent_key() is None


def test_cert_key_is_read_from_the_agent(monkeypatch):
    monkeypatch.setattr(cr, "_cert_agent_get",
                        lambda p: "KEY-123" if p == "/GETCERTKEY" else "INSTALLED")
    assert cr.cert_agent_key() == "KEY-123"


def test_unregistered_pc_is_reported_as_such(monkeypatch):
    # The agent says NOFOUND rather than failing; callers must see that.
    monkeypatch.setattr(cr, "_cert_agent_get", lambda p: "NOFOUND")
    assert cr.cert_agent_key() == cr.CERT_AGENT_NO_KEY


def test_blank_cert_key_counts_as_missing(monkeypatch):
    monkeypatch.setattr(cr, "_cert_agent_get", lambda p: "   ")
    assert cr.cert_agent_key() is None


def test_agent_endpoint_matches_thebells_own_javascript():
    # Read straight off the login page: checkLogin() calls these.
    assert cr.CERT_AGENT_BASE == "http://127.0.0.1:9999"


def test_blocked_dialog_blames_the_agent_when_it_is_down(monkeypatch):
    monkeypatch.setattr(cr, "cert_agent_running", lambda: False)
    notice = cr._login_blocked_notice(_Driver({"w": BLOCKED_HTML}, "w"))
    assert "thebellCertSetup.exe" in notice
    assert "thebellCertification" in notice     # the service to look for


def test_blocked_dialog_blames_the_browser_when_agent_is_up(monkeypatch):
    monkeypatch.setattr(cr, "cert_agent_running", lambda: True)
    notice = cr._login_blocked_notice(_Driver({"w": BLOCKED_HTML}, "w"))
    assert "보안프로그램 자체는 실행 중" in notice


def test_messages_never_name_the_wrong_product():
    # "thebell Launcher" (thebellLoginSetup.exe) is a different program; naming
    # it would send the user to install the wrong thing.
    import inspect
    assert "launcher" not in inspect.getsource(cr._login_blocked_notice).lower()
    assert "launcher" not in inspect.getsource(cr._auto_login_sync).lower()


# --- reading the page's own agent probe -------------------------------------

class _LabelDriver:
    def __init__(self, label):
        self.label = label
    def execute_script(self, *_a, **_k):
        return self.label


def test_blue_label_means_the_browser_reached_the_agent():
    assert cr._browser_reaches_agent(_LabelDriver("※ 보안프로그램이 설치되어 있습니다."), timeout=0.3)


def test_red_label_is_not_mistaken_for_blue():
    # "미설치되어 있습니다" contains "설치되어 있습니다" as a substring.
    assert not cr._browser_reaches_agent(_LabelDriver("※ 보안프로그램이 미설치되어 있습니다."), timeout=0.3)


def test_missing_label_is_not_success():
    assert not cr._browser_reaches_agent(_LabelDriver(None), timeout=0.3)


def test_raw_agent_reply_is_kept_byte_for_byte(monkeypatch):
    # The page puts the agent's reply into pseq untouched; the relay must too.
    class _Resp:
        def __init__(self, body): self.body = body
        def read(self): return self.body
        def __enter__(self): return self
        def __exit__(self, *a): return False
    monkeypatch.setattr(cr.urllib.request, "urlopen",
                        lambda req, timeout=None: _Resp(b"202511071035220482913C\r\n"))
    assert cr._cert_agent_get("/GETCERTKEY", raw=True) == "202511071035220482913C\r\n"
    assert cr._cert_agent_get("/GETCERTKEY") == "202511071035220482913C"
