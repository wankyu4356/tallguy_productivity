from __future__ import annotations

import asyncio
import hashlib
import html as _html
import re
import time
import urllib.error
import urllib.request
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

KST = ZoneInfo("Asia/Seoul")

from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import (
    TimeoutException,
    NoSuchElementException,
    NoSuchWindowException,
    InvalidSessionIdException,
    ElementNotInteractableException,
    UnexpectedAlertPresentException,
)

from app.config import settings
from app.models.schemas import ArticleInfo
from app.services.browser import (
    SeleniumContext, grant_thebell_permissions, permission_requests,
)
from app.services import sections  # which thebell lists a run reads
from app.utils.logging import get_logger

logger = get_logger(__name__)

THEBELL_BASE = "https://www.thebell.co.kr"
THEBELL_LOGIN_URL = f"{THEBELL_BASE}/LoginCert/Login.asp"
THEBELL_LOGIN_PROC_URL = f"{THEBELL_BASE}/LoginCert/LoginProc.asp"


# Pages read per section before giving up. 20 was enough for one day but cut a
# catch-up run (several missed days) short without saying so.
MAX_PAGES_PER_SECTION = 60

LOGIN_TIMEOUT = 300  # 5 minutes max wait for manual login

# How long to stay on the page after submitting credentials, so a device
# approval prompt can be answered. Generous — the user may have to reach for
# a phone — but well short of the manual-login ceiling.
DEVICE_AUTH_TIMEOUT = 180

# --- Detail-page fetch over HTTP -------------------------------------------
# The publish date and the summary both sit in the article HTML (a
# <span class="date"> and the description meta tag), so they don't need a
# rendered page. Fetching them directly, a few at a time, replaces one full
# browser navigation per article.
DETAIL_HTTP_WORKERS = 4
DETAIL_HTTP_TIMEOUT = 15
DETAIL_HTTP_RETRIES = 3

# Only a fallback: requests normally carry the browser's own User-Agent, so the
# cookies are never presented by a client that looks different from the one
# that logged in (the version here used to be frozen at 131).
_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
       "(KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36 Edg/140.0.0.0")


def _browser_ua(driver) -> str:
    try:
        ua = driver.execute_script("return navigator.userAgent") or ""
    except Exception:
        ua = ""
    return ua.replace("Headless", "") or _UA

_DETAIL_DATE_RE = re.compile(
    r'<span[^>]*class="[^"]*\bdate\b[^"]*"[^>]*>\s*'
    r'(\d{4}[-.]\d{1,2}[-.]\d{1,2}(?:\s+\d{1,2}:\d{2}(?::\d{2})?)?)',
    re.I,
)
_DETAIL_DESC_RE = re.compile(
    r'<meta[^>]+(?:property|name)=["\'](?:og:description|description)["\'][^>]*'
    r'content=["\'](.*?)["\']',
    re.I | re.S,
)


def _decode_page(raw: bytes) -> str:
    """thebell serves UTF-8 today but has historically served EUC-KR."""
    for enc in ("utf-8", "euc-kr", "cp949"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", "replace")


def _cookie_header(driver) -> str:
    """Carry the browser's session into the HTTP fetches."""
    try:
        return "; ".join(
            f"{c['name']}={c['value']}" for c in driver.get_cookies()
            if c.get("name") and c.get("value") is not None
        )
    except Exception:
        return ""


def _http_get(url: str, cookie: str, ua: str = "") -> str | None:
    headers = {"User-Agent": ua or _UA, "Accept-Language": "ko-KR,ko;q=0.9",
               "Referer": THEBELL_BASE + "/"}
    if cookie:
        headers["Cookie"] = cookie
    last: Exception | None = None
    for attempt in range(DETAIL_HTTP_RETRIES):
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=DETAIL_HTTP_TIMEOUT) as resp:
                return _decode_page(resp.read())
        except Exception as e:      # connection resets are common under load
            last = e
            time.sleep(0.4 * (attempt + 1))
    logger.debug(f"상세 HTTP 실패 | url={url} | {type(last).__name__}: {str(last)[:120]}")
    return None


def _extract_detail(page: str) -> tuple[str | None, str | None]:
    """Pull (date_text, summary) out of an article page's HTML."""
    date_text = None
    m = _DETAIL_DATE_RE.search(page)
    if m:
        date_text = m.group(1)
    else:
        m = re.search(r'(\d{4}[.\-/]\d{1,2}[.\-/]\d{1,2}\s+\d{1,2}:\d{2})', page)
        if m:
            date_text = m.group(1)

    summary = None
    m = _DETAIL_DESC_RE.search(page)
    if m:
        text = _html.unescape(m.group(1))
        text = re.sub(r"\s+", " ", text).strip()
        if len(text) >= 20:
            summary = text[:200]
    return date_text, summary


def _fetch_details_over_http(driver, targets: list[ArticleInfo]) -> list[ArticleInfo]:
    """Resolve date/summary for as many targets as possible without the browser.

    Returns the articles still unresolved, for the caller to retry in the
    browser — so a blocked or changed page costs accuracy nothing.
    """
    if not targets:
        return []
    cookie = _cookie_header(driver)
    ua = _browser_ua(driver)

    def work(a: ArticleInfo) -> ArticleInfo | None:
        page = _http_get(a.url, cookie, ua)
        if not page:
            return a
        date_text, summary = _extract_detail(page)
        if date_text and not a.published_at:
            parsed = _parse_datetime(date_text)
            if parsed:
                a.published_at = parsed
        if summary and not a.summary:
            a.summary = summary
        still_missing = (not a.published_at) or (not a.summary)
        return a if still_missing else None

    with ThreadPoolExecutor(max_workers=DETAIL_HTTP_WORKERS) as pool:
        results = list(pool.map(work, targets))
    return [a for a in results if a is not None]




# Login URL candidates ordered by likelihood (based on MHTML analysis)
_LOGIN_URLS = [
    f"{THEBELL_BASE}/LoginCert/Login.asp",
    f"{THEBELL_BASE}/front/member/login.asp",
    f"{THEBELL_BASE}/free/login/loginForm.asp",
]



# --- thebell's PC binding ----------------------------------------------------
# Worked out from thebell's login page, its legacy login script and a
# disassembly of the agent's request handler:
#
#   * thebellCertSetup.exe installs the Windows service "thebellCertification"
#     (auto-start, LocalSystem) — thebellCert.exe, an HTTP server on port 9999:
#       /INSTALL     -> "INSTALLED"
#       /GETCERTKEY  -> the file ejqpffhrmdls.tbl beside the exe, or "NOFOUND"
#       /SETCERTKEY  -> mints a key (YYYYMMDDhhnnss + 7 random digits + "C"),
#                       saves it, returns it. No public page calls it;
#                       presumably a page served after login does.
#   * That key *is* the PC: a random token in a file, not a hardware
#     fingerprint. thebell's server keeps each account's registered keys
#     ("PC 초기화" by phone, 02-724-4104); the legacy 2013 login script's
#     messages put the limit at 1 PC for Basic members, 2 otherwise.
#   * The login page: DtaLoginCheck.asp(id) answers "01" (exempt account:
#     LoginProcEx.asp, empty pseq), "02" (GET /INSTALL then /GETCERTKEY from
#     the browser, pseq = key, submit LoginProc.asp) or "03" (unknown id).
#     If the browser's /INSTALL request fails, the page opens its "로그인에
#     문제가 발생했습니다" dialog — before thebell's server sees anything.
#
# "thebell Launcher" (thebellLoginSetup.exe) is a different, older product;
# it is not what the login page talks to.
CERT_AGENT_BASE = "http://127.0.0.1:9999"
CERT_AGENT_SERVICE = "thebellCertification"
CERT_AGENT_INSTALLER = "thebellCertSetup.exe"
CERT_AGENT_TIMEOUT = 4
CERT_AGENT_NO_KEY = "NOFOUND"   # the agent's reply on a PC never registered


def _cert_agent_get(path: str, raw: bool = False) -> str | None:
    """Ask the local cert agent. None means nothing answered.

    `raw` keeps the reply byte-for-byte: what the page would have put into
    pseq. Trimmed is fine for comparisons, not for handing the key on.
    """
    try:
        req = urllib.request.Request(
            f"{CERT_AGENT_BASE}{path}",
            headers={"User-Agent": _UA, "Origin": THEBELL_BASE,
                     "Referer": THEBELL_BASE + "/"},
        )
        with urllib.request.urlopen(req, timeout=CERT_AGENT_TIMEOUT) as resp:
            body = resp.read().decode("utf-8", "replace")
            return body if raw else body.strip()
    except Exception as e:
        logger.debug(f"[보안프로그램] {path} 실패 | {type(e).__name__}: {str(e)[:120]}")
        return None


def cert_agent_running() -> bool:
    """True when the security program's service answers on this PC."""
    return _cert_agent_get("/INSTALL") == "INSTALLED"


def cert_agent_key() -> str | None:
    """This PC's key as the agent reports it ("NOFOUND" if never registered),
    or None if the agent didn't answer."""
    key = (_cert_agent_get("/GETCERTKEY") or "").strip()
    return key or None


# The page probes the agent on load from the browser: its label starts as
# "※ 보안프로그램이 미설치되어 있습니다." (red) and becomes "※ 보안프로그램이
# 설치되어 있습니다." (blue) only if that browser request succeeded. Note the
# red text contains the blue text as a substring, hence the 미설치 check.
_AGENT_LABEL_JS = (
    "var e = document.querySelector('#login_form .CERTTEXT');"
    "return e ? e.textContent : null;"
)


def _browser_reaches_agent(driver, timeout: float = 4.0) -> bool:
    """Did this browser's own request to the agent succeed?"""
    end = time.time() + timeout
    while time.time() < end:
        try:
            label = driver.execute_script(_AGENT_LABEL_JS) or ""
        except Exception:
            label = ""
        if "설치되어 있습니다" in label and "미설치" not in label:
            return True
        time.sleep(0.25)
    return False


# Runs thebell's own CheckLoginException(): DtaLoginCheck.asp, the 01/02/03
# branching, the id cookie, the form action — all the site's code. When
# `replies` is given, only the page's requests to the agent are answered with
# those strings (what the agent itself returned to us) instead of going out
# through a browser that can't reach it. Nothing else is touched.
_SITE_LOGIN_JS = r"""
var id = arguments[0], pw = arguments[1], replies = arguments[2];
var form = document.querySelector("form[name='login_form']");
if (!form || !window.jQuery || typeof window.CheckLoginException !== 'function')
  return 'no-login-page';
form.querySelector("input[name='id']").value = id;
form.querySelector("input[name='pw']").value = pw;
if (replies) {
  var AGENT = 'http://127.0.0.1:9999', real = jQuery.ajax;
  jQuery.ajax = function (opts) {
    var url = (opts && typeof opts === 'object') ? (opts.url || '') : String(opts || '');
    if (url.indexOf(AGENT) !== 0) return real.apply(this, arguments);
    var body = replies[url.slice(AGENT.length)];
    setTimeout(function () {
      if (typeof body === 'string') { if (opts.success) opts.success(body, 'success'); }
      else if (opts.error) { opts.error({status: 0, responseText: ''}, 'error', ''); }
    }, 0);
  };
}
window.CheckLoginException();
return 'ok';
"""


def _take_alert(driver) -> str | None:
    """Read and close a pending alert(). thebell reports most login failures
    this way ("아이디를 정확히…", "PC지정은 2대까지만…"), and an unread alert
    otherwise vanishes into a WebDriver exception."""
    try:
        alert = driver.switch_to.alert
        text = (alert.text or "").strip()
        alert.accept()
        return text or None
    except Exception:
        return None


def _run_site_login(
    driver, user_id: str, password: str, replies: dict | None = None,
) -> tuple[bool, str | None]:
    """Start thebell's own login. Returns (started, alert_text)."""
    try:
        result = driver.execute_script(_SITE_LOGIN_JS, user_id, password, replies)
    except UnexpectedAlertPresentException as e:
        # CheckLoginException() alerted synchronously (e.g. unknown id).
        return True, (getattr(e, "alert_text", None) or _take_alert(driver))
    except Exception as e:
        alert = _take_alert(driver)
        if alert:
            return True, alert
        logger.warning(f"[로그인] 사이트 로그인 실행 실패 | {type(e).__name__}: {str(e)[:150]}")
        return False, None
    # An alert raised inside the script doesn't always surface as an exception:
    # Edge's driver can return null with the dialog still open. Check first —
    # anything else we send would dismiss it and lose the message.
    alert = _take_alert(driver)
    if result != "ok" and not alert:
        logger.info(f"[로그인] 더벨 로그인 함수를 찾지 못함 | result={result}")
        return False, None
    return True, alert


# Alerts that end the attempt: wrong id/password, the account's PC limit
# ("PC지정은 2대까지만", "다른PC에서 접속" — fixed by calling 02-724-4104),
# or an unpaid subscription. Waiting won't change any of them.
_FINAL_ALERT_WORDS = ("아이디", "패스워드", "비밀번호", "일치",
                      "PC지정", "다른PC", "다른 PC", "PC등록", "결제")


# --- Waiting out the login ----------------------------------------------------
# The browser's 차단/허용 bar for reaching the agent is browser chrome — nothing
# here can see or click it — so it is pre-answered at driver creation
# (browser.grant_thebell_permissions). What remains below covers in-page
# confirmations, popup windows, alerts, and the rule that we never navigate
# while the user may be answering something: an earlier version loaded the
# main page right after submitting, discarding whatever was on screen.

_DEVICE_PROMPT_WORDS = (
    "기기", "단말", "디바이스", "device",
    "이 pc", "이 컴퓨터", "등록하시겠", "허용하시겠",
    "인증번호", "본인확인", "기기인증", "기기 인증",
)
_DEVICE_ALLOW_WORDS = ("허용", "확인", "등록", "예", "동의")


# thebell's own failure dialog, the one that says
#   "로그인에 문제가 발생했습니다 / 아래 두 가지 장애요인을 확인해주세요"
# and then names (1) 권한설정 문제 and (2) 보안프로그램 설치 문제. It is page
# content, so unlike the browser's permission bar this one can be read — and
# it tells the user exactly which of the two is wrong instead of leaving them
# with a five-minute timeout.
_LOGIN_BLOCKED_MARKERS = ("로그인에 문제가 발생했습니다", "장애요인을 확인")
_PERMISSION_CAUSE = "권한설정"
_SECURITY_CAUSE = "보안프로그램"


def _login_blocked_notice(driver) -> str | None:
    """Return advice if thebell is showing its login-blocked dialog."""
    try:
        text = driver.execute_script(
            "return (document.body ? document.body.innerText : '').slice(0, 6000);"
        ) or ""
    except Exception:
        return None
    if not any(m in text for m in _LOGIN_BLOCKED_MARKERS):
        return None

    # The dialog means the *browser's* request to the agent failed. Asking the
    # agent directly tells us which side is at fault.
    if cert_agent_running():
        return (
            "⚠ 브라우저가 더벨 보안프로그램에 접근하지 못했습니다 (로컬 네트워크 권한). "
            "보안프로그램 자체는 실행 중입니다. [확인]을 누르고 다시 시도해 주세요."
        )
    return (
        f"⚠ 더벨 보안프로그램({CERT_AGENT_INSTALLER})이 실행되고 있지 않습니다 "
        f"({CERT_AGENT_BASE} 응답 없음). 설치했다면 Windows 서비스 "
        f"'{CERT_AGENT_SERVICE}'가 실행 중인지 확인한 뒤 다시 시도해 주세요."
    )


def _window_handles(driver) -> list[str]:
    try:
        return list(driver.window_handles)
    except Exception:
        return []


def _ensure_live_window(driver) -> None:
    """Point the driver at a window that still exists.

    If the device-approval popup is closed while the driver is focused on it,
    every subsequent call raises NoSuchWindowException and the wait loop spins
    until it times out. Switching back to a surviving handle recovers instead.
    """
    if _alive(driver):
        return
    for handle in _window_handles(driver):
        try:
            driver.switch_to.window(handle)
        except Exception:
            continue
        if _alive(driver):
            logger.info(f"[브라우저] 닫힌 창에서 복구 | handle={handle[:12]}")
            return


# What WebDriver says when the window, or the whole browser, is no longer there.
_GONE_WORDS = (
    "no such window", "target window already closed", "web view not found",
    "invalid session id", "session deleted", "disconnected", "not connected to devtools",
    "chrome not reachable", "browser has closed", "max retries exceeded",
    "connection refused", "failed to establish a new connection",
)


def window_gone(exc: BaseException) -> bool:
    """Did this error come from the window (or the browser) going away?

    Those are worth recovering from; anything else is a page problem.
    """
    if isinstance(exc, (NoSuchWindowException, InvalidSessionIdException)):
        return True
    msg = str(exc).lower()
    return any(w in msg for w in _GONE_WORDS)


def _alive(driver) -> bool:
    """Does the focused window answer? Right after a tab is closed, EdgeDriver
    can hand back no URL at all instead of an error — that is not alive either."""
    try:
        return bool(driver.current_url)
    except Exception:
        return False


def recover_window(driver) -> bool:
    """Point the driver at a working window after its own was closed.

    Another open window is used first, then a new tab in the same browser —
    the login lives in the profile's cookies, so either carries on. False
    means the browser itself is gone.
    """
    if _alive(driver):
        return True
    _ensure_live_window(driver)
    try:
        url = (driver.current_url or "").lower()
    except Exception:
        url = None      # nothing left to switch to — a new tab may still open
    if url is not None and "thebell" in url:
        return True
    # What survived is Edge's own (a hidden new-tab prerender, about:blank):
    # work in a proper tab instead.
    try:
        driver.switch_to.new_window("tab")
        if _alive(driver):
            logger.info("[브라우저] 닫힌 창 대신 새 탭을 열었습니다")
            return True
    except Exception:
        pass
    return url is not None and _alive(driver)


def _looks_like_device_prompt(driver) -> bool:
    """Is a device-approval prompt showing in the current window?"""
    try:
        text = driver.execute_script(
            "return (document.body ? document.body.innerText : '').slice(0, 4000);"
        ) or ""
    except Exception:
        return False
    low = text.lower()
    if not any(w in low for w in _DEVICE_PROMPT_WORDS):
        return False
    return any(w in text for w in _DEVICE_ALLOW_WORDS)


def _device_prompt_window(driver, main_handle: str) -> str | None:
    """Return the handle of a window showing a device prompt, if any.

    Checks popups first — that's where thebell puts it — and leaves the driver
    focused wherever it found one so the user's click lands on a live window.
    """
    handles = _window_handles(driver)
    ordered = [h for h in handles if h != main_handle] + \
              ([main_handle] if main_handle in handles else [])
    for handle in ordered:
        try:
            driver.switch_to.window(handle)
        except Exception:
            continue
        if _looks_like_device_prompt(driver):
            return handle
    # nothing found — go back to where we started
    if main_handle in handles:
        try:
            driver.switch_to.window(main_handle)
        except Exception:
            pass
    return None


def _wait_for_login(
    driver,
    timeout: float,
    on_progress: callable | None = None,
    stage: str = "[로그인:대기]",
) -> bool:
    """Poll for a completed login without touching navigation.

    The browser belongs to the user for the duration: they may be typing
    credentials, answering the device prompt, or clicking through an
    interstitial. Any driver.get() here would undo that.
    """
    t0 = time.time()
    main_handle = None
    for h in _window_handles(driver):
        main_handle = h
        break
    known_handles = set(_window_handles(driver))
    announced_device = False
    announced_blocked = False
    checks = 0

    seen_permission_asks: set[str] = set()

    while time.time() - t0 < timeout:
        # First, before any other command: a pending alert is dismissed by
        # whichever WebDriver call comes next, and its message lost with it.
        alert_text = _take_alert(driver)
        if alert_text:
            logger.warning(f"{stage} 더벨 알림: {alert_text}")
            if on_progress:
                on_progress(f"⚠ 더벨: {alert_text}")
            if any(w in alert_text for w in _FINAL_ALERT_WORDS):
                return False

        _ensure_live_window(driver)
        checks += 1

        # If the page asks for a permission we didn't pre-grant, the browser
        # will park a 차단/허용 bar that no code can reach. Name it in the log
        # so it can be added to the granted set.
        for ask in permission_requests(driver):
            if ask not in seen_permission_asks:
                seen_permission_asks.add(ask)
                logger.info(f"{stage} 페이지가 요청한 권한: {ask}")

        if _check_logged_in(driver, quiet=True):
            logger.info(f"{stage} 성공 | elapsed={time.time()-t0:.1f}s | checks={checks}")
            return True

        # thebell says outright when it has blocked the login — relay that
        # rather than sitting here until the timeout.
        if not announced_blocked:
            notice = _login_blocked_notice(driver)
            if notice:
                announced_blocked = True
                logger.warning(f"{stage} {notice}")
                if on_progress:
                    on_progress(notice)

        # A new window is almost always the device-approval popup.
        handles = set(_window_handles(driver))
        if handles - known_handles:
            logger.info(f"{stage} 새 창 감지 | {len(handles - known_handles)}개")
            known_handles = handles

        if not announced_device:
            found = _device_prompt_window(driver, main_handle or "")
            if found:
                announced_device = True
                logger.info(f"{stage} 기기 인증 창 감지 | handle={found[:12]}")
                if on_progress:
                    on_progress("브라우저에 뜬 기기 인증 창에서 [허용]을 눌러 주세요.")

        time.sleep(1)

    logger.warning(f"{stage} 타임아웃 ({timeout:.0f}초) | checks={checks}")
    return False


# "404" only counts on its own: inside a longer number or a hash it is not an
# error code (Code=0404 is the 운송 list; article keys and asset hashes too).
_STATUS_404 = re.compile(r"(?<![0-9a-z])404(?![0-9a-z])")


def _is_error_page(driver) -> bool:
    """Check whether the current page is a 404 or error page.

    The URL's query string is not looked at: it holds the list code, and the
    운송 list (Code=0404) used to count as a 404 page every time.
    """
    page_text = driver.page_source[:3000].lower()
    current_url = driver.current_url.lower()
    url_path = urllib.parse.urlsplit(current_url).path

    title = driver.title.lower() if driver.title else ""

    error_indicators = [
        "찾을 수 없습니다",
        "찾을 수가 없습니다",
        "페이지를 찾을 수",
        "존재하지 않는 페이지",
        "요청하신 페이지",
        "not found",
        "page not found",
        "error page",
    ]

    for indicator in error_indicators:
        if indicator in page_text or indicator in title or indicator in url_path:
            logger.warning(f"에러 페이지 감지 | url={current_url} | title={driver.title} | match='{indicator}'")
            return True
    for where, text in (("page", page_text), ("title", title), ("url", url_path)):
        if _STATUS_404.search(text):
            logger.warning(f"에러 페이지 감지 | url={current_url} | title={driver.title} | match='404' in {where}")
            return True

    try:
        body = driver.find_element(By.TAG_NAME, "body")
        body_text = body.text.strip()
        if len(body_text) < 20:
            return True
    except Exception:
        pass

    return False


def _check_logged_in(driver, quiet: bool = False) -> bool:
    """Check if the user is currently logged in.

    Strategy (in order):
    1. Check cookies for session tokens (most reliable)
    2. Check for visible logout/mypage elements
    3. Check body text for '로그아웃'

    `quiet` suppresses the per-call logging — the wait loop calls this once a
    second and would otherwise bury the log in "로그인 안됨" lines.
    """
    try:
        _ensure_live_window(driver)
        current_url = driver.current_url
        title = driver.title or "(no title)"
    except Exception as e:
        if not quiet:
            logger.debug(f"로그인 확인 불가 (창 상태) | {type(e).__name__}: {str(e)[:120]}")
        return False

    # 1) Cookie-based check — only login-specific cookies, NOT generic session cookies
    # ASPSESSIONID is created for ALL visitors, so it must NOT be used here
    try:
        cookies = driver.get_cookies()
        login_cookie_names = ["theloginid", "thebellid", "loginchk",
                              "LOGINCHK", "LoginCheck", "loginid", "LOGINID"]
        for cookie in cookies:
            name = cookie.get("name", "")
            if any(name.upper() == sc.upper() for sc in login_cookie_names):
                value = cookie.get("value", "")
                if value and value not in ("", "0", "false"):
                    logger.info(f"로그인 확인됨 (쿠키) | cookie={name} | url={current_url}")
                    return True
    except Exception:
        pass

    # 2) Try to detect via JS — check if login-related JS variables exist
    try:
        result = driver.execute_script(
            "return document.querySelector(\"a[href*='LogOut'], a[href*='logout'], "
            "a[href*='Logout'], a[href*='mypage'], a[href*='MyPage']\") !== null;"
        )
        if result:
            logger.info(f"로그인 확인됨 (JS셀렉터) | url={current_url}")
            return True
    except Exception:
        pass

    # 3) CSS selectors for elements that only APPEAR when logged in
    logged_in_selectors = [
        "a[href*='LogOut']",
        "a[href*='logout']",
        "a[href*='Logout']",
        "a[href*='mypage']",
        "a[href*='MyPage']",
        ".logout", "#logout",
        "a.btn_logout",
    ]

    for sel in logged_in_selectors:
        try:
            elements = driver.find_elements(By.CSS_SELECTOR, sel)
            for el in elements:
                # Check existence even if not displayed (some sites hide in dropdown)
                href = el.get_attribute("href") or ""
                text = el.text.strip() or ""
                if href or text:
                    logger.info(f"로그인 확인됨 | url={current_url} | 요소='{sel}' → href='{href}' text='{text}'")
                    return True
        except Exception:
            continue

    # 4) Check body text for '로그아웃' (last resort)
    try:
        body = driver.find_element(By.TAG_NAME, "body")
        visible_text = body.text
        if "로그아웃" in visible_text:
            logger.info(f"로그인 확인됨 | url={current_url} | '로그아웃' 텍스트 표시")
            return True
    except Exception:
        pass

    if not quiet:
        logger.info(f"로그인 안됨 | url={current_url} | title={title}")
    return False


def _find_login_form_and_fill(driver, user_id: str, password: str) -> bool:
    """Find login form fields, fill them, and submit.

    Returns True if the form was found and submitted successfully.
    Based on MHTML analysis:
    - Main form: id="login_form", fields: input#id, input#pw
    - Modal form: id="modal_login_form", fields: input#id, input#pw
    - Submit button: a#btn1.btn_login (JS event, not form submit)
    """
    # Selectors to try for the ID field (ordered by specificity)
    id_selectors = [
        "form#login_form input#id",
        "form#login_form input[name='id']",
        "input#id[type='text']",
        "input[name='id'][type='text']",
        # Modal form fallback
        "form#modal_login_form input#id",
        "form#modal_login_form input[name='id']",
        # Generic last-resort fallbacks
        "input[type='text']",
        "input[type='email']",
    ]

    pw_selectors = [
        "form#login_form input#pw",
        "form#login_form input[name='pw']",
        "input#pw[type='password']",
        "input[name='pw'][type='password']",
        "form#modal_login_form input#pw",
        "form#modal_login_form input[name='pw']",
        # Generic last-resort fallback
        "input[type='password']",
    ]

    submit_selectors = [
        "a#btn1",
        "a.btn_login",
        "form#login_form a.btn_login",
        "button[type='submit']",
        "input[type='submit']",
    ]

    id_field = None
    pw_field = None

    # Find ID field
    for sel in id_selectors:
        try:
            el = driver.find_element(By.CSS_SELECTOR, sel)
            if el.is_displayed():
                id_field = el
                logger.debug(f"ID 필드 발견: {sel}")
                break
        except (NoSuchElementException, ElementNotInteractableException):
            continue

    # Find PW field
    for sel in pw_selectors:
        try:
            el = driver.find_element(By.CSS_SELECTOR, sel)
            if el.is_displayed():
                pw_field = el
                logger.debug(f"PW 필드 발견: {sel}")
                break
        except (NoSuchElementException, ElementNotInteractableException):
            continue

    if not id_field or not pw_field:
        logger.warning("로그인 폼 필드를 찾을 수 없습니다.")
        return False

    try:
        # Clear and fill ID
        id_field.clear()
        id_field.send_keys(user_id)
        time.sleep(0.3)

        # Clear and fill PW
        pw_field.clear()
        pw_field.send_keys(password)
        time.sleep(0.3)

        # Try to click the login button
        for sel in submit_selectors:
            try:
                btn = driver.find_element(By.CSS_SELECTOR, sel)
                if btn.is_displayed():
                    btn.click()
                    logger.info(f"로그인 버튼 클릭: {sel}")
                    return True
            except (NoSuchElementException, ElementNotInteractableException):
                continue

        # Fallback: submit the form via JS
        logger.info("로그인 버튼을 못 찾아 JS로 폼 제출 시도")
        try:
            driver.execute_script(
                "document.getElementById('login_form').submit();"
            )
            return True
        except Exception:
            pass

        # Last resort: press Enter in the password field
        from selenium.webdriver.common.keys import Keys
        pw_field.send_keys(Keys.RETURN)
        logger.info("PW 필드에서 Enter 키로 로그인 시도")
        return True

    except Exception as e:
        logger.warning(f"로그인 폼 입력 중 오류: {e}")
        return False


def _load_login_page(driver) -> bool:
    """Try login URLs until one loads successfully. Returns True if loaded."""
    stage = "[로그인:페이지로드]"
    t0 = time.time()
    for url in _LOGIN_URLS:
        logger.info(f"{stage} URL 시도: {url}")
        try:
            driver.get(url)
        except Exception as e:
            elapsed = time.time() - t0
            logger.warning(
                f"{stage} URL 타임아웃 | url={url} | "
                f"error={type(e).__name__}: {str(e)[:200]} | elapsed={elapsed:.1f}s"
            )
            continue

        time.sleep(1)

        if _is_error_page(driver):
            logger.warning(f"{stage} 에러 페이지 감지 | url={url} | title={driver.title}")
            time.sleep(1)
            if _is_error_page(driver):
                continue

        elapsed = time.time() - t0
        logger.info(f"{stage} 성공 | url={url} | elapsed={elapsed:.1f}s")
        return True

    # Fallback: open main page
    elapsed = time.time() - t0
    logger.warning(f"{stage} 모든 로그인 URL 실패 ({len(_LOGIN_URLS)}개) — 메인 페이지 시도 | elapsed={elapsed:.1f}s")
    try:
        driver.get(THEBELL_BASE)
    except Exception as e:
        logger.warning(
            f"{stage} 메인 페이지 타임아웃 | error={type(e).__name__}: {str(e)[:200]} | elapsed={time.time()-t0:.1f}s"
        )
    time.sleep(1)
    return False


# How the last login got through, for unattended runs to report:
#   path: "site"   — the browser reached the security program itself (normal)
#         "relay"  — the app passed the program's reply to the page (fallback:
#                    works, but means the browser permission is not holding)
#         "manual" — a person finished the login
#   notice: the last message thebell or the app gave when it did not work
last_login: dict = {"path": "", "notice": "", "final": False}

# What this app relies on in thebell's login page. If any of these disappears
# the site changed its login, and it is better to learn that from a morning
# alert than from a failed run.
LOGIN_CONTRACT = (
    "CheckLoginException", "DtaLoginCheck.asp", "LoginProc.asp",
    "127.0.0.1:9999/INSTALL", "127.0.0.1:9999/GETCERTKEY",
    'name="pseq"', 'name="id"', 'name="pw"', "CERTTEXT",
)


def check_login_contract() -> list[str]:
    """Names from LOGIN_CONTRACT missing in the live login page ([] = unchanged).

    A plain page load — nothing is submitted. Raises OSError when the page
    cannot be fetched at all.
    """
    page = _http_get(THEBELL_LOGIN_URL, "")
    if not page:
        raise OSError("더벨 로그인 페이지를 불러오지 못했습니다")
    return [m for m in LOGIN_CONTRACT if m not in page]


def _auto_login_sync(driver, on_progress: callable | None = None) -> bool:
    """Attempt automatic login using configured credentials.

    Submits the form and then *waits in place*. thebell may answer the
    submission with a device-approval prompt; navigating anywhere at this
    point destroys it, which is what used to turn a perfectly good login into
    a failure and a bounce back to the login page.
    """
    stage = "[로그인:자동]"
    t0 = time.time()
    user_id = settings.THEBELL_ID
    password = settings.THEBELL_PW

    if not user_id or not password:
        logger.info(f"{stage} 자격증명 미설정 — 수동 로그인으로 전환")
        return False

    def tell(msg: str) -> None:
        logger.warning(f"{stage} {msg}")
        last_login["notice"] = msg
        if on_progress:
            on_progress(msg)

    last_login.update(path="", notice="", final=False)
    logger.info(f"{stage} 시작 | user_id={user_id[:3]}***")
    _load_login_page(driver)

    # Which way can the device check go? A key file uploaded on the setup page
    # wins: the page's two questions to the security program are answered
    # with it — what the program itself would reply from that same file — so
    # the program need not be installed here. Otherwise the page has already
    # asked the agent from this browser; its label says whether that worked.
    replies = None
    stored_key = (settings.THEBELL_DEVICE_KEY or "").strip()
    if stored_key:
        from app.services import device_key
        # Byte for byte what the program serves from that file — its leading
        # Chr(1) included, as the page would have received it.
        replies = {"/INSTALL": "INSTALLED", "/GETCERTKEY": device_key.served(stored_key)}
        last_login["path"] = "file"
        logger.info(f"{stage} 등록한 기기 인증 파일로 진행 (인증키 {len(device_key.key_of(stored_key))}자)")
    elif _browser_reaches_agent(driver):
        last_login["path"] = "site"
        logger.info(f"{stage} 브라우저 → 보안프로그램 연결 확인 — 더벨 로그인 그대로 진행")
    else:
        # The browser couldn't. Find out whether the agent is there at all.
        if not cert_agent_running():
            tell(f"⚠ 더벨 보안프로그램({CERT_AGENT_INSTALLER})이 실행되고 있지 않습니다 "
                 f"({CERT_AGENT_BASE} 응답 없음). 설치했다면 Windows 서비스 "
                 f"'{CERT_AGENT_SERVICE}'가 실행 중인지 확인해 주세요.")
            return False
        raw_key = _cert_agent_get("/GETCERTKEY", raw=True)
        key = (raw_key or "").strip()
        if not key:
            tell("⚠ 보안프로그램이 기기 인증키를 돌려주지 않았습니다. 브라우저에서 직접 로그인해 주세요.")
            return False
        if key == CERT_AGENT_NO_KEY:
            # First login on this PC registers it, and that step needs a browser
            # that can reach the agent itself. Pushing an unregistered PC
            # through here could use up one of the account's 1–2 PC slots.
            tell("⚠ 이 PC는 아직 더벨에 등록되지 않았습니다. 평소 쓰는 Edge에서 더벨에 "
                 "한 번 로그인해 주세요 (권한 창이 뜨면 [허용]). 그 뒤로는 자동으로 됩니다.")
            return False
        logger.info(f"{stage} 브라우저가 보안프로그램에 닿지 않음 — 보안프로그램 응답을 대신 전달 "
                    f"(인증키 {len(key)}자)")
        # Relay the reply untouched — exactly what the page itself would have
        # received and put into pseq.
        replies = {"/INSTALL": "INSTALLED", "/GETCERTKEY": raw_key}
        last_login["path"] = "relay"

    started, alert_text = _run_site_login(driver, user_id, password, replies)
    if alert_text:
        tell(f"⚠ 더벨: {alert_text}")
        if any(w in alert_text for w in _FINAL_ALERT_WORDS):
            # thebell refused the account itself (wrong password, PC limit…).
            # Trying again cannot help and may lock the account.
            last_login["final"] = True
            return False
    if not started:
        # The page no longer has thebell's login function: drive its button.
        started = _find_login_form_and_fill(driver, user_id, password)
    if not started:
        logger.warning(f"{stage} 폼 제출 실패 — 수동 로그인으로 전환 | elapsed={time.time()-t0:.1f}s")
        return False

    time.sleep(1.5)
    _ensure_live_window(driver)

    # A redirect to the security-program install page is a real block.
    # (The normal login page always contains "보안프로그램이 설치되어 있습니다",
    # so matching that text would flag every login.)
    try:
        if "install" in driver.current_url.lower():
            logger.warning(
                f"{stage} 보안 프로그램 설치 페이지로 리다이렉트 | url={driver.current_url} | "
                f"elapsed={time.time()-t0:.1f}s"
            )
            return False
    except Exception as e:
        logger.warning(f"{stage} 보안 프로그램 확인 중 오류 | error={type(e).__name__}: {e}")

    # Wrong credentials — say so plainly instead of silently waiting 5 minutes.
    try:
        page_source = driver.page_source
        for ind in ("아이디 또는 비밀번호", "로그인 실패", "입력해 주세요", "확인해 주세요"):
            if ind in page_source:
                logger.warning(f"{stage} 로그인 실패 메시지 | match='{ind}' | elapsed={time.time()-t0:.1f}s")
                last_login["final"] = True
                last_login["notice"] = "아이디 또는 비밀번호를 확인해 주세요."
                if on_progress:
                    on_progress("⚠ 아이디 또는 비밀번호를 확인해 주세요. 브라우저에서 직접 로그인해 주세요.")
                return False
    except Exception as e:
        logger.warning(f"{stage} 로그인 오류 확인 중 예외 | error={type(e).__name__}: {e}")

    # Already through? Then we're done without waiting at all.
    if _check_logged_in(driver):
        logger.info(f"{stage} 성공! | elapsed={time.time()-t0:.1f}s")
        return True

    # Otherwise sit on the page: a device prompt may be waiting for a click.
    if _looks_like_device_prompt(driver) or len(_window_handles(driver)) > 1:
        if on_progress:
            on_progress("기기 인증 대기 중입니다. 브라우저에 차단/허용 알림이 "
                        "보이면 [허용]을 눌러 주세요.")
        logger.info(f"{stage} 기기 인증 대기 중")

    if _wait_for_login(driver, DEVICE_AUTH_TIMEOUT, on_progress, f"{stage}:대기"):
        logger.info(f"{stage} 성공! | elapsed={time.time()-t0:.1f}s")
        return True

    logger.warning(
        f"{stage} 결과 불확실 — 수동 로그인으로 전환 | url={driver.current_url} | "
        f"elapsed={time.time()-t0:.1f}s"
    )
    return False


def _manual_login_sync(
    driver,
    timeout: int = LOGIN_TIMEOUT,
    on_progress: callable | None = None,
) -> bool:
    """Wait for the user to finish logging in themselves.

    Only loads the login page when the browser isn't already somewhere useful:
    if auto-login left a device prompt or a half-finished form on screen,
    reloading would throw the user's progress away.
    """
    stage = "[로그인:수동]"
    t0 = time.time()

    _ensure_live_window(driver)
    on_login_surface = False
    try:
        url = (driver.current_url or "").lower()
        on_login_surface = ("thebell.co.kr" in url
                            and ("login" in url or "cert" in url or "member" in url))
    except Exception:
        pass
    if len(_window_handles(driver)) > 1 or _looks_like_device_prompt(driver):
        on_login_surface = True     # a prompt is open — do not navigate

    if not on_login_surface:
        _load_login_page(driver)

    logger.info(f"{stage} 브라우저에서 더벨 로그인을 완료하세요 (최대 {timeout}초 대기)...")
    if on_progress:
        on_progress("브라우저에서 더벨 로그인을 완료해 주세요. "
                    "주소창 아래에 차단/허용 알림이 뜨면 [허용]을 눌러 주세요.")

    ok = _wait_for_login(driver, timeout, on_progress, stage)
    if not ok:
        logger.error(f"{stage} 타임아웃 ({timeout}초)")
    return ok


def _login_sync(driver, on_progress: callable | None = None, unattended: bool = False) -> bool:
    """Combined login: try auto-login first, then wait for the user.

    unattended: nobody is at the screen, so a failed automatic login is the
    answer — do not sit for five minutes waiting for a click.
    """
    stage = "[로그인]"
    t0 = time.time()
    logger.info(f"{stage} ===== 로그인 프로세스 시작 =====")

    # Idempotent — the driver already did this at creation. Repeated here so a
    # context built by another path still gets the prompt answered.
    grant_thebell_permissions(driver)

    try:
        if _auto_login_sync(driver, on_progress):
            logger.info(f"{stage} 자동 로그인으로 완료 | total_elapsed={time.time()-t0:.1f}s")
            return True
    except Exception as e:
        logger.warning(
            f"{stage} 자동 로그인 중 예외 | error={type(e).__name__}: {str(e)[:200]} | "
            f"elapsed={time.time()-t0:.1f}s"
        )

    if unattended:
        logger.warning(f"{stage} 자동 로그인 실패 (무인 실행 — 수동 대기 없음) | "
                       f"elapsed={time.time()-t0:.1f}s")
        return False

    logger.info(f"{stage} 수동 로그인 모드로 전환 | elapsed={time.time()-t0:.1f}s")
    result = _manual_login_sync(driver, on_progress=on_progress)
    if result:
        last_login["path"] = "manual"
    logger.info(
        f"{stage} ===== 로그인 프로세스 종료 | result={'성공' if result else '실패'} | "
        f"total_elapsed={time.time()-t0:.1f}s ====="
    )
    return result


def relogin_sync(driver, on_progress: callable | None = None, unattended: bool = False) -> bool:
    """Log in again mid-run, on the same window (used when an article comes
    back as the logged-out version)."""
    try:
        return _login_sync(driver, on_progress, unattended)
    except Exception as e:
        logger.error(f"[로그인] 재로그인 오류 | {type(e).__name__}: {str(e)[:200]}")
        return False


async def login(context: SeleniumContext, on_progress: callable | None = None,
                unattended: bool = False) -> bool:
    """Login to TheBell. Tries auto-login first, then manual. Returns True on success."""
    try:
        return await asyncio.to_thread(_login_sync, context.driver, on_progress, unattended)
    except Exception as e:
        logger.error(
            f"[로그인] 치명적 오류 | error={type(e).__name__}: {str(e)[:300]}",
            exc_info=True,
        )
        return False


def _short_date(now: datetime, month: int, day: int, hour: int = 0, minute: int = 0) -> datetime:
    """A date written without its year. Lists only show past articles, so a
    result well in the future means the year just rolled over: "12-31" read on
    2 January is last year's, not eleven months ahead (which used to count as
    "inside the window" and pull every old article into January's first runs)."""
    dt = datetime(now.year, month, day, hour, minute, tzinfo=KST)
    if dt - now > timedelta(days=2):
        dt = dt.replace(year=now.year - 1)
    return dt


def _parse_datetime(date_str: str, now: datetime | None = None) -> datetime | None:
    """Parse TheBell date string into datetime."""
    date_str = date_str.strip()
    now = now or datetime.now(KST)

    patterns = [
        # Full: 2026.03.09 09:27 or 2026-03-09 09:27
        (r"(\d{4})[.\-/](\d{1,2})[.\-/](\d{1,2})\s+(\d{1,2}):(\d{2})", "full_datetime"),
        # Date only: 2026.03.09
        (r"(\d{4})[.\-/](\d{1,2})[.\-/](\d{1,2})", "date_only"),
        # Short: 03-09 09:27 or 03.09 09:27 (no year)
        (r"(\d{1,2})[.\-/](\d{1,2})\s+(\d{1,2}):(\d{2})", "short_datetime"),
        # Short date only: 03-09 or 03.09
        (r"(\d{1,2})[.\-/](\d{1,2})$", "short_date"),
    ]
    for pat, kind in patterns:
        m = re.match(pat, date_str)
        if m:
            groups = m.groups()
            try:
                if kind == "full_datetime":
                    return datetime(int(groups[0]), int(groups[1]), int(groups[2]),
                                    int(groups[3]), int(groups[4]), tzinfo=KST)
                elif kind == "date_only":
                    return datetime(int(groups[0]), int(groups[1]), int(groups[2]),
                                    tzinfo=KST)
                elif kind == "short_datetime":
                    return _short_date(now, int(groups[0]), int(groups[1]),
                                       int(groups[2]), int(groups[3]))
                elif kind == "short_date":
                    return _short_date(now, int(groups[0]), int(groups[1]))
            except (ValueError, OverflowError):
                continue
    return None


def _make_article_id(url: str, title: str) -> str:
    """Generate a stable ID for an article based on its unique key in the URL."""
    # Extract TheBell article key from URL (e.g., sn=12345 or key=20260309...)
    import urllib.parse
    parsed = urllib.parse.urlparse(url)
    params = urllib.parse.parse_qs(parsed.query)
    # TheBell uses 'sn' or 'key' as article identifiers
    article_key = params.get("sn", params.get("key", params.get("SN", params.get("KEY", [""]))))[0]
    if article_key:
        return hashlib.md5(article_key.encode()).hexdigest()[:12]
    # Fallback: use URL path + title
    raw = f"{parsed.path}:{title}"
    return hashlib.md5(raw.encode()).hexdigest()[:12]




def _diagnose_page(driver) -> str:
    """Diagnose current page state for troubleshooting."""
    current_url = driver.current_url
    title = driver.title or "(no title)"
    body_text = ""
    try:
        body_text = driver.find_element(By.TAG_NAME, "body").text[:300]
    except Exception:
        pass

    if any(kw in current_url.lower() for kw in ["login", "logincert", "loginform"]):
        return f"세션 만료 (로그인 리다이렉트) | url={current_url}"

    bot_indicators = ["접근이 차단", "차단", "비정상", "자동화", "bot", "blocked", "denied", "captcha"]
    for ind in bot_indicators:
        if ind in body_text.lower() or ind in title.lower():
            return f"봇 감지/접근 차단 | match='{ind}' | url={current_url}"

    if _is_error_page(driver):
        return f"에러 페이지 | url={current_url} | title={title}"

    if len(body_text.strip()) < 50:
        return f"빈 페이지 | url={current_url} | body_len={len(body_text.strip())}"

    return f"셀렉터 매칭 실패 | url={current_url} | title={title} | body={body_text[:150]}"


def _navigate_to_main(driver):
    """Navigate to TheBell main page."""
    stage = "[네비게이션:메인]"
    t0 = time.time()
    try:
        driver.get(THEBELL_BASE)
        logger.info(f"{stage} 성공 | elapsed={time.time()-t0:.1f}s")
    except Exception as e:
        logger.warning(
            f"{stage} 타임아웃 (부분 로드로 계속) | error={type(e).__name__}: {str(e)[:200]} | elapsed={time.time()-t0:.1f}s"
        )
    time.sleep(1)


# Article links are what every list page is actually waited on for.
_LIST_READY_CSS = 'a[href*="newsview.asp"], a[href*="NewsView.asp"]'


def _wait_for_list(driver, timeout: float = 4.0) -> bool:
    """Return as soon as the list page has article links.

    pageLoadStrategy is `eager`, so driver.get() comes back at
    DOMContentLoaded and the rows may land a moment later. The old code paid a
    flat sleep(1) after every navigation and every page turn; this usually
    returns in a fraction of that and waits longer only when it has to.
    """
    try:
        WebDriverWait(driver, timeout).until(
            EC.presence_of_element_located((By.CSS_SELECTOR, _LIST_READY_CSS))
        )
        return True
    except TimeoutException:
        return False
    except Exception:
        # Never let the optimisation itself break navigation.
        time.sleep(0.5)
        return False


def _navigate_to_section(driver, section_code: str) -> bool:
    """Navigate directly to a section page by its code.

    URL pattern: /front/NewsList.asp?Code={section_code}
    """
    stage = f"[네비게이션:섹션={section_code}]"
    t0 = time.time()
    url = f"{THEBELL_BASE}/front/NewsList.asp?Code={section_code}"
    logger.info(f"{stage} 이동 시작 | url={url}")
    try:
        driver.get(url)
        logger.info(f"{stage} 페이지 로드 완료 | elapsed={time.time()-t0:.1f}s")
    except Exception as e:
        if window_gone(e):
            raise       # not a slow page: the window is gone (crawl loop recovers)
        logger.warning(
            f"{stage} 페이지 로드 타임아웃 (부분 로드로 계속) | "
            f"error={type(e).__name__}: {str(e)[:200]} | elapsed={time.time()-t0:.1f}s"
        )
        # Page may be partially loaded but still usable — continue
    _wait_for_list(driver)

    if _is_error_page(driver):
        logger.error(f"{stage} 에러 페이지 | url={driver.current_url} | title={driver.title} | elapsed={time.time()-t0:.1f}s")
        return False

    current_url = driver.current_url.lower()
    if any(kw in current_url for kw in ["login", "logincert", "loginform"]):
        logger.error(f"{stage} 세션 만료 — 로그인 리다이렉트 | url={driver.current_url} | elapsed={time.time()-t0:.1f}s")
        return False

    return True


def _click_next_page(driver) -> bool:
    """Click the next page link in pagination. Returns False if no more pages."""
    # Common pagination container selectors (TheBell uses various patterns)
    paging_selectors = [
        ".paging", ".pagination", ".page_num", ".page_nav",
        ".pageNum", "#paging", ".board_paging",
        # TheBell-specific selectors
        "div.paging_wrap", "div.paging_area", ".page_control",
        "td[align='center']",  # old-style table-based pagination
    ]

    # Strategy 0: Try JavaScript-based pagination (TheBell often uses goPage/goList)
    try:
        # Find current page number from the page
        current_page = driver.execute_script("""
            // Look for active/current page indicator
            var selectors = [
                '.paging strong', '.paging .on', '.paging b',
                '.pagination .active', '.page_num strong',
                'td strong', 'td b.on', 'td span.on'
            ];
            for (var i = 0; i < selectors.length; i++) {
                var el = document.querySelector(selectors[i]);
                if (el) {
                    var num = el.textContent.trim();
                    if (/^\\d+$/.test(num)) return parseInt(num);
                }
            }
            return 0;
        """)
        if current_page and current_page > 0:
            next_page = current_page + 1
            # Try common TheBell JS pagination functions
            for func in ["goPage", "goList", "fn_goPage", "movePage"]:
                try:
                    result = driver.execute_script(f"""
                        if (typeof {func} === 'function') {{
                            {func}({next_page});
                            return true;
                        }}
                        return false;
                    """)
                    if result:
                        logger.info(f"JS 페이지네이션: {func}({next_page})")
                        _wait_for_list(driver)
                        return True
                except Exception:
                    continue

            # Try clicking a link/element with onclick containing page number
            try:
                onclick_els = driver.find_elements(
                    By.XPATH,
                    f"//*[contains(@onclick, '{next_page}') and ("
                    f"contains(@onclick, 'goPage') or "
                    f"contains(@onclick, 'goList') or "
                    f"contains(@onclick, 'movePage') or "
                    f"contains(@onclick, 'fn_goPage'))]"
                )
                for el in onclick_els:
                    txt = el.text.strip()
                    if txt == str(next_page) or not txt:
                        if el.is_displayed():
                            logger.info(f"onclick 페이지네이션 클릭: {next_page}")
                            el.click()
                            _wait_for_list(driver)
                            return True
            except Exception:
                pass
    except Exception:
        pass

    # Strategy 1: Find a "next" or "다음" button
    for sel in paging_selectors:
        try:
            container = driver.find_elements(By.CSS_SELECTOR, sel)
            if not container:
                continue
            # Search for links and also images/buttons that act as next
            clickables = container[0].find_elements(By.CSS_SELECTOR, "a, button, img")
            for link in clickables:
                text = link.text.strip()
                title_attr = (link.get_attribute("title") or "").lower()
                alt_attr = (link.get_attribute("alt") or "").lower()
                src_attr = (link.get_attribute("src") or "").lower()
                onclick = (link.get_attribute("onclick") or "").lower()
                if (text in ["다음", "›", "»", ">", "Next", ">>"]
                    or "다음" in title_attr or "next" in title_attr
                    or "다음" in alt_attr or "next" in alt_attr
                    or "next" in src_attr
                    or "btn_next" in src_attr or "btn_right" in src_attr):
                    if link.is_displayed():
                        logger.info(f"다음 페이지 클릭: '{text or title_attr or alt_attr}'")
                        link.click()
                        _wait_for_list(driver)
                        return True
        except Exception:
            continue

    # Strategy 2: Find page number links and click the next number
    try:
        active_selectors = [
            ".paging strong", ".paging .on", ".paging b",
            ".pagination .active", ".page_num strong", ".page_num .on",
            "td strong", "td b",
        ]
        for sel in active_selectors:
            actives = driver.find_elements(By.CSS_SELECTOR, sel)
            if actives:
                current_num = actives[0].text.strip()
                if current_num.isdigit():
                    next_num = str(int(current_num) + 1)
                    # Search up to 3 parent levels for sibling links
                    ancestor = actives[0]
                    for _ in range(3):
                        ancestor = ancestor.find_element(By.XPATH, "./..")
                        sibling_links = ancestor.find_elements(By.TAG_NAME, "a")
                        for link in sibling_links:
                            if link.text.strip() == next_num and link.is_displayed():
                                logger.info(f"페이지 {next_num} 클릭")
                                link.click()
                                _wait_for_list(driver)
                                return True
                break
    except Exception:
        pass

    # Strategy 3: URL-based pagination
    try:
        current_url = driver.current_url
        if "NewsList.asp" in current_url:
            import urllib.parse
            parsed = urllib.parse.urlparse(current_url)
            params = urllib.parse.parse_qs(parsed.query)
            current_page = int(params.get("Page", params.get("page", ["1"]))[0])
            next_url = current_url
            if "Page=" in current_url or "page=" in current_url:
                next_url = re.sub(r'[Pp]age=\d+', f'Page={current_page + 1}', current_url)
            else:
                sep = "&" if "?" in current_url else "?"
                next_url = f"{current_url}{sep}Page={current_page + 1}"
            # Only try if we haven't visited page > 1 already and this is page 1
            if current_page == 1 or "Page=" in current_url:
                logger.info(f"URL 기반 페이지네이션: Page={current_page + 1}")
                try:
                    driver.get(next_url)
                except Exception as e:
                    logger.warning(f"페이지네이션 타임아웃 (부분 로드로 계속): {type(e).__name__}")
                _wait_for_list(driver)
                return True
    except Exception:
        pass

    logger.info("더 이상 페이지 없음")
    return False


def _crawl_current_page(driver, category_label: str) -> list[ArticleInfo]:
    """Extract articles from the currently loaded page."""
    stage = f"[크롤링:페이지파싱:{category_label}]"
    t0 = time.time()
    articles = []
    time.sleep(1)

    # Check for problems first
    current_url = driver.current_url.lower()
    if any(kw in current_url for kw in ["login", "logincert", "loginform"]):
        logger.error(f"{stage} 세션 만료 — 로그인 리다이렉트 | url={driver.current_url}")
        return []

    if _is_error_page(driver):
        logger.warning(f"{stage} 에러 페이지 | url={driver.current_url} | title={driver.title}")
        return []

    # Find article links — newsview.asp is the TheBell article page
    link_selectors = [
        'a[href*="newsview.asp"]',
        'a[href*="NewsView.asp"]',
        'a[href*="newsView.asp"]',
    ]

    seen_urls = set()
    for sel in link_selectors:
        try:
            link_els = driver.find_elements(By.CSS_SELECTOR, sel)
            for el in link_els:
                try:
                    href = el.get_attribute("href") or ""
                    full_text = el.text.strip()

                    if not full_text or len(full_text) < 5:
                        continue
                    if href in seen_urls:
                        continue
                    seen_urls.add(href)

                    if not href.startswith("http"):
                        href = THEBELL_BASE + href if href.startswith("/") else f"{THEBELL_BASE}/{href}"

                    # --- Extract title (heading child) vs summary (body child) ---
                    title = full_text
                    summary = ""

                    # Try to get title from a heading-like child inside <a>
                    title_tags = ["strong", "b", "dt", "h3", "h4", "em.tit", "span.tit", "span.title"]
                    for tag in title_tags:
                        try:
                            title_el = el.find_element(By.CSS_SELECTOR, tag)
                            t = title_el.text.strip()
                            if t and len(t) >= 5:
                                title = t
                                break
                        except Exception:
                            continue

                    # Try to get summary from a body-like child inside <a>
                    summary_tags = ["p", "dd", "span.summary", "span.desc", "span.txt"]
                    for tag in summary_tags:
                        try:
                            summary_el = el.find_element(By.CSS_SELECTOR, tag)
                            s = summary_el.text.strip()
                            if s and s != title and len(s) >= 10:
                                summary = s
                                break
                        except Exception:
                            continue

                    # If title still contains summary text, clean it
                    if summary and title.startswith(summary):
                        title = title[: len(title) - len(summary)].strip()
                    elif summary and summary in title:
                        title = title.replace(summary, "").strip()

                    # If no child-level title found but full_text has summary baked in,
                    # split: title is everything before the summary
                    if not summary and title == full_text and len(full_text) > 80:
                        # full_text may be "Title Summary..." — skip, keep as title only
                        pass

                    if not title or len(title) < 5:
                        continue

                    # --- Extract date from parent/sibling/ancestor ---
                    date_str = ""
                    published_at = None
                    date_css = (
                        ".date, .time, .datetime, span.txt_time, .news_date, "
                        ".txt_date, .article_date, .news_time, .regdate, "
                        "em.date, span.date, dd.date"
                    )
                    try:
                        # Search up to 3 ancestor levels
                        ancestor = el
                        for _ in range(3):
                            ancestor = ancestor.find_element(By.XPATH, "./..")
                            date_els = ancestor.find_elements(By.CSS_SELECTOR, date_css)
                            for d_el in date_els:
                                dt = d_el.text.strip()
                                parsed = _parse_datetime(dt) if dt else None
                                if parsed:
                                    date_str = dt
                                    published_at = parsed
                                    break
                            if published_at:
                                break
                    except Exception:
                        pass

                    # --- Extract summary from parent if not found inside <a> ---
                    if not summary:
                        try:
                            parent = el.find_element(By.XPATH, "./..")
                            summary_css = ".summary, .desc, .lead, p"
                            summary_els = parent.find_elements(
                                By.CSS_SELECTOR, summary_css
                            )
                            for s_el in summary_els:
                                # Skip elements inside the <a> tag (already checked)
                                try:
                                    s_el.find_element(By.XPATH, f"ancestor::a")
                                    continue  # inside an <a> tag, skip
                                except Exception:
                                    pass
                                txt = s_el.text.strip()
                                if txt and txt != title and len(txt) >= 15:
                                    summary = txt
                                    break
                        except Exception:
                            pass

                    article = ArticleInfo(
                        id=_make_article_id(href, title),
                        title=title,
                        url=href,
                        category=category_label.split(" - ")[0] if " - " in category_label else category_label,
                        subcategory=category_label,
                        published_at=published_at,
                        summary=summary[:200] if summary else "",
                    )
                    articles.append(article)
                except Exception:
                    continue
        except Exception:
            continue

    elapsed = time.time() - t0
    logger.info(f"{stage} 완료 | 기사={len(articles)}개 | url={driver.current_url} | elapsed={elapsed:.1f}s")
    return articles


def _fetch_article_details(driver, articles: list[ArticleInfo], on_progress=None,
                           use_browser: bool = True) -> None:
    """Fetch publish dates and summaries for articles missing them by visiting detail pages.

    use_browser=False: the browser is gone, so stop after the HTTP pass —
    the leftovers keep their list-page values (undated ones stay in).
    """
    stage = "[크롤링:상세정보]"
    t0 = time.time()
    # Articles needing date OR summary
    needs_detail = [
        a for a in articles
        if (not a.published_at or not a.summary)
        and a.url
        and "thebell.co.kr" in a.url
        and "newsview" in a.url.lower()
    ]
    if not needs_detail:
        logger.info(f"{stage} 보완 필요 기사 없음 — 건너뜀")
        return

    logger.info(f"{stage} 시작 | 대상={len(needs_detail)}개 / 전체={len(articles)}개")
    if on_progress:
        on_progress(f"기사 상세정보 보완 중... ({len(needs_detail)}개)")

    # Fast path: the date and summary live in the article HTML, so fetch them
    # directly — a few at a time — instead of driving the browser to every
    # article in turn. Whatever this can't resolve falls through to the
    # browser loop below, so nothing is lost when a page doesn't cooperate.
    t_http = time.time()
    before = len(needs_detail)
    try:
        needs_detail = _fetch_details_over_http(driver, needs_detail)
    except Exception as e:
        logger.warning(
            f"{stage} HTTP 보완 실패 — 브라우저로 전체 처리 | {type(e).__name__}: {str(e)[:150]}"
        )
    resolved = before - len(needs_detail)
    logger.info(
        f"{stage} HTTP 보완 | 해결={resolved}/{before}개 | "
        f"브라우저 필요={len(needs_detail)}개 | elapsed={time.time()-t_http:.1f}s"
    )
    if on_progress:
        on_progress(f"상세정보 {resolved}/{before}개 빠른 보완 완료")

    if not needs_detail:
        elapsed = time.time() - t0
        logger.info(f"{stage} 완료 (HTTP만으로 처리) | elapsed={elapsed:.1f}s")
        if on_progress:
            on_progress(f"상세정보 보완 완료 ({elapsed:.0f}초)")
        return
    if not use_browser:
        logger.warning(f"{stage} 브라우저가 없어 {len(needs_detail)}개는 목록 정보로 둡니다")
        return

    logger.info(f"{stage} 브라우저 폴백 시작 | 대상={len(needs_detail)}개")

    # Save current URL to return later
    original_url = driver.current_url

    # Use JavaScript to extract date+time from article detail pages
    # TheBell detail pages typically have date info in various structures
    date_script = """
    // Strategy 0: meta tags (most reliable — structured data, not display text)
    var metaSelectors = [
        'meta[property="article:published_time"]',
        'meta[property="og:article:published_time"]',
        'meta[name="pubdate"]',
        'meta[name="date"]',
        'meta[name="DC.date.issued"]',
        'meta[itemprop="datePublished"]',
        'time[datetime]'
    ];
    for (var i = 0; i < metaSelectors.length; i++) {
        var el = document.querySelector(metaSelectors[i]);
        if (el) {
            var val = el.getAttribute('content') || el.getAttribute('datetime') || '';
            if (val) {
                // ISO format: 2026-03-10T09:30:00 or 2026-03-10 09:30
                var isoMatch = val.match(/(\\d{4})[\\-](\\d{1,2})[\\-](\\d{1,2})[T\\s](\\d{1,2}):(\\d{2})/);
                if (isoMatch) return isoMatch[1] + '.' + isoMatch[2] + '.' + isoMatch[3] + ' ' + isoMatch[4] + ':' + isoMatch[5];
                var dateOnly = val.match(/(\\d{4})[\\-](\\d{1,2})[\\-](\\d{1,2})/);
                if (dateOnly) return dateOnly[1] + '.' + dateOnly[2] + '.' + dateOnly[3];
            }
        }
    }

    // Strategy 1: Look for elements with common date-related classes
    var dateSelectors = [
        '.articleView .article_info .date',
        '.articleView .article_info .datetime',
        '.view_top .date', '.view_top .datetime',
        '.news_date', '.article_date',
        '.view_header .date', '.view_header span.time',
        'span.writeDate', '.regdate',
        '.articleHeader .date', '.articleHeader time',
        '.article_head .date', '.article_head time',
        '.view_article .date', '.view_cont .date',
        '.article_info', '.news_info', '.view_info',
        '.article_header .info', '.news_header .info'
    ];
    for (var i = 0; i < dateSelectors.length; i++) {
        var el = document.querySelector(dateSelectors[i]);
        if (el) {
            var t = el.textContent.trim();
            // Check if text contains a full datetime pattern (date + time)
            var fullMatch = t.match(/(\\d{4}[.\\-\\/]\\d{1,2}[.\\-\\/]\\d{1,2}\\s+\\d{1,2}:\\d{2})/);
            if (fullMatch) return fullMatch[1];
        }
    }

    // Strategy 2: Search the entire page for datetime patterns (date + time)
    var body = document.body ? document.body.innerText : '';
    var fullDateTimeMatch = body.match(/(\\d{4}[.\\-\\/]\\d{1,2}[.\\-\\/]\\d{1,2}\\s+\\d{1,2}:\\d{2})/);
    if (fullDateTimeMatch) return fullDateTimeMatch[1];

    // Strategy 3: Look for date and time in separate adjacent elements
    var allEls = document.querySelectorAll('span, em, time, div, p, td');
    var datePattern = /\\d{4}[.\\-\\/]\\d{1,2}[.\\-\\/]\\d{1,2}/;
    var timePattern = /\\d{1,2}:\\d{2}/;
    for (var i = 0; i < allEls.length; i++) {
        var t = allEls[i].textContent.trim();
        if (datePattern.test(t) && t.length < 30) {
            // Check if this element also has time
            var dtMatch = t.match(/(\\d{4}[.\\-\\/]\\d{1,2}[.\\-\\/]\\d{1,2})\\s*(\\d{1,2}:\\d{2})?/);
            if (dtMatch) {
                if (dtMatch[2]) return dtMatch[1] + ' ' + dtMatch[2];
                // Check next sibling or parent's children for time
                var nextEl = allEls[i].nextElementSibling;
                if (nextEl) {
                    var nt = nextEl.textContent.trim();
                    var tm = nt.match(/(\\d{1,2}:\\d{2})/);
                    if (tm) return dtMatch[1] + ' ' + tm[1];
                }
                // Return date only as last resort
                return dtMatch[1];
            }
        }
    }
    return '';
    """

    # Script to extract article summary/body text
    summary_script = """
    // Try common article body selectors
    var bodySelectors = [
        '.articleView .article_content', '.articleView .article_body',
        '.view_cont', '.news_content', '.article_body',
        '.view_article', '#article_body', '#newsContent',
        '.article_txt', '.news_body', '.article_view'
    ];
    for (var i = 0; i < bodySelectors.length; i++) {
        var el = document.querySelector(bodySelectors[i]);
        if (el) {
            var text = el.innerText.trim();
            if (text.length > 30) {
                // Return first 200 chars as summary
                return text.substring(0, 200);
            }
        }
    }
    return '';
    """

    date_fetched = 0
    summary_fetched = 0
    no_time_count = 0
    consecutive_errors = 0
    for a in needs_detail:
        try:
            need_date = not a.published_at
            need_summary = not a.summary

            logger.debug(f"상세정보 방문: {a.title[:40]} | url={a.url}")
            try:
                driver.get(a.url)
            except Exception as e:
                logger.warning(f"상세페이지 타임아웃 (부분 로드로 계속): {a.title[:30]} | {type(e).__name__}")
            time.sleep(0.5)
            consecutive_errors = 0  # reset on successful navigation

            # Extract date if needed
            if need_date:
                date_text = driver.execute_script(date_script)
                if date_text:
                    parsed = _parse_datetime(date_text)
                    if parsed:
                        a.published_at = parsed
                        date_fetched += 1
                        if not (parsed.hour or parsed.minute):
                            no_time_count += 1
                            logger.debug(f"날짜만 추출(시간 없음): '{date_text}' → {parsed} | {a.title[:40]}")
                    else:
                        logger.debug(f"날짜 파싱 실패: '{date_text}' | {a.title[:40]}")
                else:
                    # Last resort: search page source HTML for datetime
                    try:
                        page_src = driver.page_source
                        src_match = re.search(
                            r'(\d{4}[.\-/]\d{1,2}[.\-/]\d{1,2}\s+\d{1,2}:\d{2})', page_src
                        )
                        if src_match:
                            parsed = _parse_datetime(src_match.group(1))
                            if parsed:
                                a.published_at = parsed
                                date_fetched += 1
                                logger.debug(f"HTML 소스에서 날짜 추출: '{src_match.group(1)}' | {a.title[:40]}")
                    except Exception:
                        pass
                    if not a.published_at:
                        logger.debug(f"날짜 요소 없음 | {a.title[:40]} | url={a.url}")

            # Extract summary if needed
            if need_summary:
                try:
                    summary_text = driver.execute_script(summary_script)
                    if summary_text and len(summary_text) >= 20:
                        a.summary = summary_text[:200]
                        summary_fetched += 1
                except Exception:
                    pass

        except Exception as e:
            consecutive_errors += 1
            err_msg = str(e).lower()
            is_session_dead = (
                window_gone(e)
                or "unable to receive message from renderer" in err_msg
            )
            if is_session_dead or consecutive_errors >= 3:
                idx = needs_detail.index(a) if a in needs_detail else -1
                logger.warning(
                    f"상세정보 수집 중단 | reason={'session_dead' if is_session_dead else f'consecutive_errors={consecutive_errors}'} | "
                    f"진행={idx + 1}/{len(needs_detail)} | "
                    f"날짜추출={date_fetched}개 | article={a.title[:40]} | "
                    f"url={a.url} | error={type(e).__name__}: {str(e)[:200]}"
                )
                break
            logger.debug(f"상세정보 추출 실패: {a.title[:30]} | url={a.url} | {type(e).__name__}: {e}")
            continue

    elapsed = time.time() - t0
    logger.info(
        f"{stage} 완료 | HTTP해결={resolved}개 | 브라우저대상={len(needs_detail)}개 | "
        f"날짜추출={date_fetched}개 | 요약추출={summary_fetched}개 | 시간미포함={no_time_count}개 | "
        f"연속에러={consecutive_errors} | elapsed={elapsed:.1f}s"
    )
    if on_progress:
        on_progress(
            f"상세정보 보완: 빠른 처리 {resolved}개 + 브라우저 "
            f"날짜 {date_fetched}개, 요약 {summary_fetched}개 ({elapsed:.0f}초)"
        )

    # Return to original page
    try:
        driver.get(original_url)
        time.sleep(1)
    except Exception:
        pass


def _crawl_section_sync(
    driver,
    category_label: str,
    date_from: datetime,
    date_to: datetime,
    on_progress: callable | None = None,
    info: dict | None = None,
) -> list[ArticleInfo]:
    """Crawl articles from the currently navigated section with pagination.

    `info`, when given, receives {"pages": n, "truncated": bool}.
    """
    stage = f"[크롤링:섹션:{category_label}]"
    t0 = time.time()
    all_articles = []
    seen_ids = set()
    page_num = 1
    max_pages = MAX_PAGES_PER_SECTION
    truncated = False
    consecutive_undated_pages = 0  # track pages with no datable articles
    logger.info(f"{stage} 시작 | date_range={date_from.strftime('%Y-%m-%d %H:%M')}~{date_to.strftime('%Y-%m-%d %H:%M')}")

    while page_num <= max_pages:
        articles = _crawl_current_page(driver, category_label)

        if not articles:
            if page_num == 1:
                diag = _diagnose_page(driver)
                logger.warning(f"기사 0개 | {category_label} | {diag}")
                if on_progress:
                    on_progress(f"⚠ {category_label}: {diag}")
            break

        # Detect duplicate pages (pagination didn't change content)
        new_ids = {a.id for a in articles}
        if new_ids.issubset(seen_ids):
            logger.info(f"중복 페이지 감지 — 페이지네이션 중단 | {category_label} 페이지 {page_num}")
            break
        seen_ids.update(new_ids)

        # Filter by date window — undated articles are ALWAYS included (never miss)
        dated_count = 0
        last_dated_is_old = False
        for a in articles:
            if a.published_at:
                dated_count += 1
                last_dated_is_old = a.published_at < date_from
                if date_from <= a.published_at <= date_to:
                    all_articles.append(a)
                elif a.published_at < date_from:
                    pass
                # future dates: include (clock skew tolerance)
                else:
                    all_articles.append(a)
            else:
                # No date info — MUST include; date will be verified via detail page
                all_articles.append(a)

        # Track consecutive pages where no article had a parseable date
        if dated_count == 0:
            consecutive_undated_pages += 1
        else:
            consecutive_undated_pages = 0

        if on_progress:
            on_progress(f"{category_label}: {len(all_articles)}개 수집 중... (페이지 {page_num})")

        # The list runs newest-first, so the window is behind us once the page
        # *ends* on an old article. One old article elsewhere on the page (a
        # pinned or re-published piece) used to end the section right there,
        # dropping everything on the following pages.
        if last_dated_is_old:
            break

        # Safety: if 3+ consecutive pages have zero parseable dates,
        # we're likely in an area where date parsing is broken.
        # Include what we collected (all undated articles are kept)
        # and rely on detail-page date fetch + post-filter.
        if consecutive_undated_pages >= 3:
            logger.warning(
                f"연속 {consecutive_undated_pages}페이지 날짜 파싱 불가 — "
                f"페이지네이션 중단 | {category_label} 페이지 {page_num} | "
                f"수집된 기사 {len(all_articles)}개 (상세페이지에서 날짜 보완 예정)"
            )
            break

        if page_num >= max_pages:
            truncated = True
            logger.warning(f"{stage} 페이지 상한({max_pages}) 도달 — 더 오래된 기사는 읽지 못했습니다")
            if on_progress:
                on_progress(f"⚠ {category_label}: 페이지 상한({max_pages})에 닿아 일부만 수집했습니다")
            break

        # Try to go to next page
        if not _click_next_page(driver):
            break

        page_num += 1

    if info is not None:
        info.update(pages=page_num, truncated=truncated)
    elapsed = time.time() - t0
    logger.info(
        f"{stage} 완료 | 기사={len(all_articles)}개 | 페이지={page_num} | elapsed={elapsed:.1f}s"
    )
    if on_progress:
        on_progress(f"{category_label}: {len(all_articles)}개 수집 완료 ({elapsed:.0f}초)")

    return all_articles


async def crawl_all_categories(
    context: SeleniumContext,
    date_from: datetime,
    date_to: datetime,
    on_progress: callable | None = None,
    report: dict | None = None,
    plan: list[tuple[str, str]] | None = None,
    relogin: callable | None = None,
) -> list[ArticleInfo]:
    """Crawl all target categories by navigating directly to section URLs.

    `plan` is the (label, code) lists to read, by default the ones chosen on
    the settings page (app/services/sections.py). `report`, when given, receives {"sections": [{label, code, count, error,
    truncated}], "failed": [labels], "truncated": [labels], "crashed": bool,
    "browser_lost": bool, "reopened": bool} so an unattended run can tell "no
    news" from "a section did not load".

    A closed window costs at most the list being read: the crawl moves to
    another window or a new tab and reads that list again. If the browser
    itself is gone and `relogin` is given, it opens a fresh one once
    (context.reopen_sync), logs in with relogin(driver) and carries on. Either
    way the articles collected before are returned, never thrown away.
    """

    section_codes = list(plan) if plan is not None else sections.plan()
    # Filled as the crawl goes, so even an unexpected failure returns what was read.
    kept: dict = {"articles": [], "sections": []}

    def say(msg: str) -> None:
        if on_progress:
            on_progress(msg)

    def _crawl_sync():
        stage = "[크롤링:전체]"
        t_total = time.time()
        driver = context.driver
        all_articles: list[ArticleInfo] = kept["articles"]
        seen_ids = set()
        seen_titles = set()

        # Per-section tracking for summary
        section_results = kept["sections"]  # (label, code, article_count, elapsed, error_msg)
        truncated_sections: list[str] = []
        reopened = False
        browser_lost = False

        def get_window_back(label: str) -> bool:
            """The window went away while `label` was being read. Use another
            one, or (once per crawl) open the browser again and log back in."""
            nonlocal driver, reopened
            if recover_window(driver):
                logger.warning(f"{stage} 닫힌 창 대신 남은 창/새 탭으로 계속 | section={label}")
                say(f"브라우저 창이 닫혀 다른 창에서 '{label}'부터 이어서 읽습니다")
                return True
            reopen = getattr(context, "reopen_sync", None)
            if reopened or relogin is None or reopen is None:
                return False
            reopened = True
            logger.warning(f"{stage} 브라우저 종료 — 새로 열고 다시 로그인 | section={label}")
            say("⚠ 브라우저가 닫혀 새 창을 열고 다시 로그인합니다. "
                "수집이 끝날 때까지 창을 닫지 마세요.")
            try:
                if not reopen():
                    return False
                driver = context.driver
                if not relogin(driver):
                    logger.error(f"{stage} 새 창에서 다시 로그인하지 못했습니다")
                    return False
            except Exception as e:
                logger.error(f"{stage} 브라우저 다시 열기 실패 | {type(e).__name__}: {str(e)[:200]}")
                return False
            logger.info(f"{stage} 새 창 로그인 완료 — {label}부터 이어서 수집")
            say(f"다시 로그인했습니다 — '{label}'부터 이어서 읽습니다")
            return True

        logger.info(
            f"{stage} ===== 크롤링 시작 ===== | "
            f"date_range={date_from.strftime('%Y-%m-%d %H:%M')}~{date_to.strftime('%Y-%m-%d %H:%M')} | "
            f"sections={len(section_codes)}개"
        )

        i = 0
        retried: set[int] = set()
        while i < len(section_codes):
            label, code = section_codes[i]
            t_section = time.time()
            say(f"카테고리 수집 시작: {label}")

            sec_info: dict = {}
            try:
                if not _navigate_to_section(driver, code):
                    elapsed_s = time.time() - t_section
                    error_msg = f"섹션 이동 실패 (Code={code})"
                    section_results.append((label, code, 0, elapsed_s, error_msg))
                    logger.error(f"{stage} {error_msg} | elapsed={elapsed_s:.1f}s")
                    say(f"⚠ '{label}' {error_msg}")
                    i += 1
                    continue
                articles = _crawl_section_sync(driver, label, date_from, date_to,
                                               on_progress, sec_info)
                # A page turn into a closed window looks like the last page.
                # Check, so the list is read again instead of cut short.
                if not _alive(driver):
                    raise NoSuchWindowException("window closed while reading the list")
            except Exception as e:
                elapsed_s = time.time() - t_section
                # Whatever the error says, a window that no longer answers is
                # the cause (a closed tab can first surface as an empty URL).
                if not window_gone(e) and _alive(driver):
                    error_msg = f"섹션 크롤링 예외: {type(e).__name__}: {str(e)[:200]}"
                    section_results.append((label, code, 0, elapsed_s, error_msg))
                    logger.error(f"{stage} {error_msg} | elapsed={elapsed_s:.1f}s", exc_info=True)
                    say(f"⚠ '{label}' 크롤링 오류: {type(e).__name__}")
                    i += 1
                    continue
                logger.warning(f"{stage} 창 닫힘 | section={label} | "
                               f"{type(e).__name__}: {str(e)[:150]}")
                say(f"⚠ '{label}'을(를) 읽는 중 브라우저 창이 닫혔습니다")
                back = get_window_back(label)
                if back and i not in retried:
                    retried.add(i)
                    continue        # the same list again, in the window we got back
                section_results.append((label, code, 0, elapsed_s, "브라우저 창이 닫힘"))
                if back:
                    i += 1
                    continue
                browser_lost = True
                for rest_label, rest_code in section_codes[i + 1:]:
                    section_results.append((rest_label, rest_code, 0, 0.0, "브라우저가 닫혀 읽지 못함"))
                missed = [l for l, _ in section_codes[i:]]
                logger.error(f"{stage} 브라우저 종료 — 남은 목록 {len(missed)}개 건너뜀: {missed}")
                say(f"⚠ 브라우저가 닫혀 {len(missed)}개 목록({', '.join(missed)})을 읽지 못했습니다. "
                    f"앞서 모은 기사 {len(all_articles)}개로 계속합니다.")
                break

            new_count = 0
            for a in articles:
                # Deduplicate by ID and by title
                title_key = a.title.strip()
                if a.id not in seen_ids and title_key not in seen_titles:
                    seen_ids.add(a.id)
                    seen_titles.add(title_key)
                    all_articles.append(a)
                    new_count += 1

            elapsed_s = time.time() - t_section
            section_results.append((label, code, new_count, elapsed_s, None))
            if sec_info.get("truncated"):
                truncated_sections.append(label)
            logger.info(
                f"{stage} 섹션 완료: {label} | 신규={new_count}개 (중복제외) | "
                f"원본={len(articles)}개 | elapsed={elapsed_s:.1f}s"
            )
            i += 1

        if len(all_articles) == 0:
            msg = ("브라우저가 닫혀 기사를 하나도 모으지 못했습니다" if browser_lost else
                   "전체 크롤링 결과 0개 — 로그인 만료, 봇 차단, 또는 사이트 구조 변경 가능성")
            logger.error(f"{stage} {msg}")
            say(f"⚠ {msg}")
        else:
            # Fetch dates for undated articles from detail pages
            # This may fail if browser session dies — that's OK,
            # we still return what we have (undated articles are kept)
            try:
                _fetch_article_details(driver, all_articles, on_progress,
                                       use_browser=not browser_lost)
            except Exception as e:
                logger.warning(
                    f"{stage} 상세정보 보완 중 오류 (수집된 기사는 유지) | "
                    f"error={type(e).__name__}: {str(e)[:200]}"
                )
                say("⚠ 상세정보 보완 중 오류 — 수집된 기사는 유지됩니다")

            # Post-filter: ONLY remove articles with confirmed old dates
            # Articles without dates are ALWAYS kept (never risk missing)
            before_count = len(all_articles)
            all_articles = [
                a for a in all_articles
                if not a.published_at or (date_from <= a.published_at <= date_to)
            ]
            kept["articles"] = all_articles
            filtered_count = before_count - len(all_articles)
            if filtered_count > 0:
                logger.info(f"{stage} 날짜 확인 후 범위 외 기사 {filtered_count}개 제거")
                say(f"날짜 확인 후 범위 외 기사 {filtered_count}개 제거")

            say(f"전체 크롤링 완료: 총 {len(all_articles)}개 기사 수집")

        # ===== Final Summary =====
        total_elapsed = time.time() - t_total
        success_sections = [r for r in section_results if r[4] is None]
        failed_sections = [r for r in section_results if r[4] is not None]
        total_articles = sum(r[2] for r in section_results)

        summary_lines = [
            f"{stage} ===== 크롤링 완료 요약 =====",
            f"  총 소요시간: {total_elapsed:.1f}s",
            f"  날짜 범위: {date_from.strftime('%Y-%m-%d %H:%M')} ~ {date_to.strftime('%Y-%m-%d %H:%M')}",
            f"  섹션: 성공={len(success_sections)}/{len(section_codes)} | 실패={len(failed_sections)}/{len(section_codes)}",
            f"  총 기사: {len(all_articles)}개 (필터 전: {total_articles}개)",
        ]
        if reopened or browser_lost:
            summary_lines.append(f"  브라우저: 다시 열기={'예' if reopened else '아니오'} | "
                                 f"끝까지 복구 못함={'예' if browser_lost else '아니오'}")
        for label, code, count, elapsed_s, err in section_results:
            status = f"✓ {count}개 ({elapsed_s:.1f}s)" if err is None else f"✗ {err} ({elapsed_s:.1f}s)"
            summary_lines.append(f"  [{code}] {label}: {status}")
        if failed_sections:
            summary_lines.append("  --- 실패 상세 ---")
            for label, code, _, elapsed_s, err in failed_sections:
                summary_lines.append(f"  [{code}] {label}: {err}")

        logger.info("\n".join(summary_lines))
        if report is not None:
            report.update(
                sections=[{"label": l, "code": c, "count": n, "error": err,
                           "truncated": l in truncated_sections}
                          for l, c, n, _, err in section_results],
                failed=[r[0] for r in failed_sections],
                truncated=truncated_sections, crashed=False,
                browser_lost=browser_lost, reopened=reopened)

        success_msg = f"크롤링 요약: {len(success_sections)}/{len(section_codes)} 섹션 성공, 총 {len(all_articles)}개 기사 ({total_elapsed:.0f}초)"
        say(success_msg)
        if failed_sections:
            fail_names = ", ".join(r[0] for r in failed_sections)
            say(f"⚠ 실패 섹션: {fail_names}")

        return all_articles

    try:
        return await asyncio.to_thread(_crawl_sync)
    except Exception as e:
        logger.error(
            f"[크롤링:전체] 치명적 오류 | type={type(e).__name__} | "
            f"message={str(e)[:300]} | "
            f"date_range={date_from.strftime('%Y-%m-%d')}~{date_to.strftime('%Y-%m-%d')} | "
            f"categories={len(section_codes)}개 | 그때까지 모은 기사={len(kept['articles'])}개",
            exc_info=True,
        )
        # Whatever was read before the failure is still good news.
        got = list(kept["articles"])
        try:
            got = [a for a in got
                   if not a.published_at or (date_from <= a.published_at <= date_to)]
        except Exception:
            pass        # keep them all rather than fail a second time
        done = {r[0] for r in kept["sections"] if r[4] is None}
        if report is not None:
            report.update(
                sections=[{"label": l, "code": c, "count": n, "error": err, "truncated": False}
                          for l, c, n, _, err in kept["sections"]],
                failed=[l for l, _ in section_codes if l not in done],
                truncated=[], crashed=True, error=f"{type(e).__name__}: {str(e)[:200]}")
        if got:
            say(f"⚠ 수집 중 오류가 났지만 그때까지 모은 기사 {len(got)}개는 그대로 씁니다")
        return got
