from __future__ import annotations

import asyncio
import os
import subprocess
import sys
import time
from pathlib import Path

from selenium import webdriver
from selenium.webdriver.edge.options import Options

# selenium >= 4.28 resolves `webdriver.Edge` lazily through importlib, so a
# frozen build's static analysis never sees the concrete module and the exe
# dies with "No module named 'selenium.webdriver.edge.webdriver'". Importing
# it by name here makes the dependency visible to PyInstaller. Do not remove.
from selenium.webdriver.edge.webdriver import WebDriver as _EdgeWebDriver  # noqa: F401
from selenium.webdriver.edge.service import Service as _EdgeService  # noqa: F401

from app.config import settings
from app.utils.logging import get_logger

logger = get_logger(__name__)

# JavaScript to remove webdriver fingerprint after page load
_STEALTH_JS = """
Object.defineProperty(navigator, 'webdriver', {get: () => undefined});
window.navigator.chrome = {runtime: {}};
Object.defineProperty(navigator, 'languages', {get: () => ['ko-KR', 'ko', 'en-US', 'en']});
Object.defineProperty(navigator, 'plugins', {get: () => [1, 2, 3, 4, 5]});
"""

# thebell certifies the PC through a local agent: thebellCertSetup.exe installs
# the Windows service "thebellCertification", an HTTP server on port 9999. The
# login page calls it *from the browser*:
#
#   GET http://127.0.0.1:9999/INSTALL     -> "INSTALLED"
#   GET http://127.0.0.1:9999/GETCERTKEY  -> device key, or "NOFOUND"
#
# A public page reaching 127.0.0.1 is gated by Chromium's Local Network Access
# rules — the 차단/허용 bar under the address bar, which no automation can
# click. When that request fails, thebell shows its "로그인에 문제가
# 발생했습니다" dialog: the dialog is the error branch of that very request,
# not a verdict from thebell's server.
#
# Loopback (127.0.0.1) has its own permission: `loopbackNetwork` in CDP,
# `loopback_network` in prefs — separate from `localNetwork` (private IPs).
# Verified on Edge 159 by whether the request goes through, which is the only
# honest test: the permission *state* reads "granted" for the wrong name too.
#
# Two traps, both of which an earlier version of this code fell into:
#  1. Browser.grantPermissions REJECTS every permission it doesn't list for
#     the origin. Granting only `localNetworkAccess` turned loopback from
#     "prompt" into "denied", so the user could not even press 허용.
#  2. An unknown name fails the whole call, and the names differ between
#     browser versions — so each is probed on its own and the accepted set is
#     granted together in one final call.
THEBELL_ORIGINS = (
    "https://www.thebell.co.kr",
    "https://thebell.co.kr",
)

# All the names a build might use for "this page may reach local addresses".
# Only `loopbackNetwork` is needed on current builds; the other two cover
# builds from before the loopback/private split. Scoped to thebell only.
_LOCAL_ACCESS_PERMISSIONS = ("loopbackNetwork", "localNetwork", "localNetworkAccess")

# Same allowance as a persisted, origin-scoped exception, for the case where a
# CDP call fails. Deliberately NOT a profile-wide default: with a default, any
# origin in this profile — including the third-party ad frames on thebell's
# pages — could reach the agent, and it answers /GETCERTKEY to anyone
# (Access-Control-Allow-Origin: *). Verified: exception -> other origins stay
# blocked; profile-wide default -> they get through.
_ALLOW = {"setting": 1}
_THEBELL_PATTERNS = {f"{o}:443,*": _ALLOW for o in THEBELL_ORIGINS}
_LOCAL_ACCESS_PREFS = {
    "profile.content_settings.exceptions.loopback_network": _THEBELL_PATTERNS,
    "profile.content_settings.exceptions.local_network_access": _THEBELL_PATTERNS,
    # An earlier build set this profile-wide default to "allow", and prefs
    # persist in the profile. Put it back to "ask" (3) so the leftover doesn't
    # keep letting every site reach the local network.
    "profile.default_content_setting_values.local_network_access": 3,
}

# Records what the page actually asked for, so the log can say which permission
# was in play if the flow ever changes.
_PERMISSION_PROBE_JS = """
(function () {
  window.__permAsks = [];
  try {
    var orig = Notification && Notification.requestPermission;
    if (orig) {
      Notification.requestPermission = function () {
        window.__permAsks.push('notifications');
        return orig.apply(Notification, arguments);
      };
    }
  } catch (e) {}
  try {
    var q = navigator.permissions && navigator.permissions.query;
    if (q) {
      navigator.permissions.query = function (d) {
        try { window.__permAsks.push('query:' + (d && d.name)); } catch (e) {}
        return q.apply(navigator.permissions, arguments);
      };
    }
  } catch (e) {}
})();
"""


def _grant(driver, origin: str, names: list[str]) -> None:
    driver.execute_cdp_cmd("Browser.grantPermissions",
                           {"origin": origin, "permissions": names})


def grant_thebell_permissions(driver) -> bool:
    """Let thebell's pages reach the local cert agent without a prompt.

    Returns True if the loopback-capable grant landed for at least one origin.
    Failure is not fatal: the origin-scoped prefs still apply, and failing
    that the user can press 허용 themselves.
    """
    granted_names: list[str] = []
    ok = False
    for origin in THEBELL_ORIGINS:
        names = list(_LOCAL_ACCESS_PERMISSIONS)
        try:
            _grant(driver, origin, names)          # the usual case: all known
            granted_names, ok = names, True
            continue
        except Exception:
            pass
        # This build rejects one of the names. Find out which it knows, one at
        # a time (each such call briefly denies the rest — harmless here, no
        # thebell page is open yet)...
        accepted = []
        for name in names:
            try:
                _grant(driver, origin, [name])
                accepted.append(name)
            except Exception:
                continue
        if not accepted:
            logger.debug(f"권한 사전 허용 불가 | origin={origin} | 알려진 권한 이름 없음")
            continue
        # ...then grant them together: each call replaces the last and denies
        # whatever it omits, so the final call must carry every accepted name.
        try:
            _grant(driver, origin, accepted)
            granted_names, ok = accepted, True
        except Exception as e:
            logger.debug(f"권한 사전 허용 실패 | origin={origin} | {type(e).__name__}: {e}")
    if ok:
        logger.info(f"더벨 로컬 접근 권한 사전 허용 | {', '.join(granted_names)}")
    else:
        logger.warning(
            "로컬 접근 권한을 미리 허용하지 못했습니다 — 브라우저에 차단/허용 창이 뜨면 [허용]을 눌러 주세요."
        )
    return ok


def permission_requests(driver) -> list[str]:
    """What the current page asked permission for, if anything."""
    try:
        return driver.execute_script("return window.__permAsks || [];") or []
    except Exception:
        return []


def _clean_profile_locks(profile_dir: Path) -> None:
    """Remove stale Singleton lock files left by a previously crashed/closed
    Edge so the persistent profile isn't reported as 'already in use'.

    If a real Edge process still holds the lock, unlink raises and we leave it.
    """
    for name in ("SingletonLock", "SingletonCookie", "SingletonSocket"):
        lock = profile_dir / name
        try:
            if lock.is_symlink() or lock.exists():
                lock.unlink()
        except OSError:
            pass


def kill_orphans(profile_dir: Path) -> int:
    """End Edge/EdgeDriver processes a crashed run left holding `profile_dir`.

    Matches on the profile path in the command line, so the user's own Edge
    windows (different profile) are never touched. Returns how many were ended.
    """
    marker = str(Path(profile_dir).resolve())
    killed = 0
    try:
        if sys.platform == "win32":
            script = (
                "Get-CimInstance Win32_Process -Filter \"Name='msedge.exe' OR Name='msedgedriver.exe'\" | "
                "Where-Object { $_.CommandLine -and $_.CommandLine.Contains($env:TB_PROFILE) } | "
                "ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue; $_.ProcessId }"
            )
            out = subprocess.run(
                ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                capture_output=True, text=True, timeout=30,
                env={**os.environ, "TB_PROFILE": marker},
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            killed = len([l for l in out.stdout.split() if l.strip().isdigit()])
        else:
            out = subprocess.run(["pgrep", "-f", marker], capture_output=True, text=True, timeout=10)
            for pid in out.stdout.split():
                if pid.isdigit() and int(pid) != os.getpid():
                    try:
                        os.kill(int(pid), 9)
                        killed += 1
                    except OSError:
                        pass
    except Exception as e:
        logger.debug(f"남은 브라우저 정리 생략: {e}")
    if killed:
        logger.warning(f"이전 실행이 남긴 브라우저 프로세스 {killed}개 정리 | profile={marker}")
        time.sleep(1.0)
    return killed


class SeleniumContext:
    """Wraps a WebDriver instance."""

    def __init__(self, driver: webdriver.Edge, reopen=None):
        self.driver = driver
        self._reopen = reopen   # () -> a fresh driver on the same profile

    def reopen_sync(self) -> bool:
        """Swap a browser that went away mid-run for a fresh one.

        Same profile, so the device approval carries over; the caller logs in
        again. False when this context was built without a way to reopen.
        Raises if the new browser cannot start (the old one stays referenced,
        so close() still works).
        """
        if self._reopen is None:
            return False
        try:
            self.driver.quit()      # ends the dead session's EdgeDriver
        except Exception:
            pass
        self.driver = self._reopen()
        return True

    async def close(self):
        await asyncio.to_thread(self.driver.quit)


class BrowserManager:
    def __init__(self):
        self._base_args: list[str] = []
        self._experimental: dict = {}
        self._started: bool = False
        self._edge_version: str = ""
        self._warmup: asyncio.Task | None = None

    async def start(self):
        self._base_args = [
            "--window-size=1280,900",
            "--lang=ko-KR",
            "--no-sandbox",
            "--disable-gpu",
            "--disable-dev-shm-usage",
            # Anti-bot detection
            "--disable-blink-features=AutomationControlled",
        ]
        self._experimental = {
            "excludeSwitches": ["enable-automation"],
            "useAutomationExtension": False,
            # Origin-scoped fallback for the CDP grant (see _LOCAL_ACCESS_PREFS).
            "prefs": dict(_LOCAL_ACCESS_PREFS),
        }

        # The warm-up runs in the background: it can take many seconds (Edge
        # starting, EdgeDriver downloading the first time), and the app's
        # window should not wait for it. The first browser anyone asks for
        # waits instead (new_context below).
        self._warmup = asyncio.create_task(self._warm_up())
        self._started = True
        logger.info("BrowserManager started")

    async def _warm_up(self) -> None:
        # Warm-up WITHOUT the persistent profile. The warm-up only triggers the
        # Selenium Manager / EdgeDriver download. Using the persistent profile
        # here would leave a lock that blocks the real (profiled) browser from
        # launching with "user data directory is already in use".
        try:
            driver = await asyncio.to_thread(
                self._create_driver, settings.BROWSER_HEADLESS, False
            )
            self._edge_version = str(driver.capabilities.get("browserVersion", ""))
            await asyncio.to_thread(driver.quit)
            logger.info("Browser warm-up complete (Edge + EdgeDriver ready)")
        except Exception as e:
            logger.warning(f"Browser warm-up failed: {e}")

    async def stop(self):
        self._started = False
        task, self._warmup = self._warmup, None
        if task is not None and not task.done():
            # Let it finish and quit its Edge rather than leave one running.
            try:
                await asyncio.wait_for(asyncio.shield(task), timeout=15)
            except Exception:
                task.cancel()
        logger.info("BrowserManager stopped")

    async def new_context(self, headless: bool | None = None,
                          profile_dir: Path | None = None) -> SeleniumContext:
        """Create a new browser context.

        Args:
            headless: Override headless setting. None uses config default.
                      False forces visible GUI (for manual/auto login).
            profile_dir: Persistent profile to use (default: BROWSER_PROFILE_DIR).
                      Unattended runs pass their own so they never collide with
                      a window the user has open in the app.
        """
        if not self._started:
            raise RuntimeError("BrowserManager not started. Call start() first.")
        if self._warmup is not None and not self._warmup.done():
            await asyncio.shield(self._warmup)
        eff_headless = settings.BROWSER_HEADLESS if headless is None else headless
        driver = await asyncio.to_thread(self._create_driver, eff_headless, True, profile_dir)
        driver.set_page_load_timeout(settings.NAVIGATION_TIMEOUT_MS / 1000)
        return SeleniumContext(driver, reopen=lambda: self._reopen(eff_headless, profile_dir))

    def _reopen(self, headless: bool, profile_dir: Path | None) -> webdriver.Edge:
        """A fresh browser for a context whose window was closed mid-run.

        If Edge is still shutting down it holds the profile and the new launch
        fails; then the leftovers on *this* profile are ended and it tries once
        more (the user's own Edge, on another profile, is never touched).
        """
        try:
            driver = self._create_driver(headless, True, profile_dir)
        except Exception as e:
            logger.warning(f"브라우저 다시 열기 실패 — 남은 프로세스 정리 후 재시도 | "
                           f"{type(e).__name__}: {str(e)[:150]}")
            kill_orphans(profile_dir or settings.BROWSER_PROFILE_DIR)
            driver = self._create_driver(headless, True, profile_dir)
        driver.set_page_load_timeout(settings.NAVIGATION_TIMEOUT_MS / 1000)
        return driver

    def _user_agent_arg(self) -> str | None:
        """A normal Edge User-Agent carrying this machine's real Edge version.

        Only headless needs it (its default UA announces "Headless"). The value
        used to be hard-coded at Edge 131 for every window, so the UA string
        and the browser's own version hints drifted further apart with each
        Edge update — the kind of mismatch bot filters look for.
        """
        major = self._edge_version.split(".")[0]
        if not major.isdigit():
            return None
        return ("--user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                f"Chrome/{major}.0.0.0 Safari/537.36 Edg/{major}.0.0.0")

    def _create_driver(self, headless: bool, use_profile: bool,
                       profile_dir: Path | None = None) -> webdriver.Edge:
        opts = Options()
        opts.page_load_strategy = "eager"
        for arg in self._base_args:
            opts.add_argument(arg)
        for key, val in self._experimental.items():
            opts.add_experimental_option(key, val)
        if headless:
            opts.add_argument("--headless=new")
            ua = self._user_agent_arg()
            if ua:
                opts.add_argument(ua)

        # Persistent user profile so the user's "허용(Allow)" choice for
        # thebell's security-program launcher survives restarts — clicked once,
        # remembered thereafter. Only real contexts use it (not the warm-up).
        if use_profile:
            profile_dir = (profile_dir or settings.BROWSER_PROFILE_DIR).resolve()
            profile_dir.mkdir(parents=True, exist_ok=True)
            _clean_profile_locks(profile_dir)
            opts.add_argument(f"--user-data-dir={profile_dir}")
            opts.add_argument("--profile-directory=Default")
            opts.add_argument("--no-first-run")
            opts.add_argument("--no-default-browser-check")
            logger.info(f"Edge persistent profile: {profile_dir}")

        driver = webdriver.Edge(options=opts)
        if not self._edge_version:
            self._edge_version = str(driver.capabilities.get("browserVersion", ""))
            if headless and self._user_agent_arg():
                # First launch on this machine: the version was unknown, so this
                # window still says "Headless". Start again with the real one.
                driver.quit()
                return self._create_driver(headless, use_profile, profile_dir)

        # Inject stealth script to hide webdriver fingerprint
        try:
            driver.execute_cdp_cmd(
                "Page.addScriptToEvaluateOnNewDocument",
                {"source": _STEALTH_JS},
            )
        except Exception as e:
            logger.debug(f"CDP stealth injection skipped: {e}")

        # Answer thebell's device-permission prompt before it can be asked.
        if use_profile:
            grant_thebell_permissions(driver)
            try:
                driver.execute_cdp_cmd(
                    "Page.addScriptToEvaluateOnNewDocument",
                    {"source": _PERMISSION_PROBE_JS},
                )
            except Exception as e:
                logger.debug(f"권한 프로브 주입 생략: {e}")

        return driver

    @property
    def is_running(self) -> bool:
        return self._started
