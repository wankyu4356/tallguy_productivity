"""The system tray icon: the app keeps running in the background.

Clawd sits in the notification area. Click him to open the clipper; he walks
while a job runs and wears a coloured dot when something needs you. Closing
the browser tab no longer stops anything — 종료 in his menu does.

He also tells how the daily unattended run went. That one is a process of its
own, so he reads what it leaves in state/ (app/auto/state.py).
"""
from __future__ import annotations

import json
import os
import sys
import threading
import webbrowser
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

from app.utils.logging import get_logger

logger = get_logger(__name__)

TITLE = "더벨 News Clipper"

# --- Clawd as a 16 x 16 icon -------------------------------------------------
# Drawn apart from the web sprite (app/static/js/clawd.js): a tray icon has
# to read at 16 pixels, so this is the plain silhouette and nothing more.
_PALETTE = {
    "o": (217, 119, 87, 255),    # body
    "d": (178, 88, 60, 255),     # shade
    "k": (31, 30, 29, 255),      # eyes
    "p": (244, 166, 160, 255),   # cheeks
}
_BADGES = {
    "done": (34, 197, 94, 255),
    "attention": (245, 158, 11, 255),
    "error": (239, 68, 68, 255),
}
FRAMES = ("idle", "walk1", "walk2", "happy")


def clawd_grid(frame: str = "idle", badge: str | None = None) -> list[str]:
    """The 16 x 16 icon as rows of palette letters ('.' is clear)."""
    g = [["."] * 16 for _ in range(16)]

    def fill(x0: int, x1: int, y: int, c: str = "o") -> None:
        for x in range(x0, x1 + 1):
            g[y][x] = c

    for y in (3, 4, 5, 6, 9):
        fill(2, 13, y)
    fill(2, 13, 10, "d")
    for y in (7, 8):                 # the arms run the full width
        fill(0, 15, y)
    if frame == "happy":             # ^ ^ and pink cheeks
        g[5][4] = g[5][11] = "k"
        g[6][3] = g[6][12] = "p"
    else:
        for y in (5, 6):
            g[y][4] = g[y][11] = "k"
    down = {"idle": (3, 5, 10, 12), "happy": (3, 5, 10, 12),
            "walk1": (3, 10), "walk2": (5, 12)}[frame]
    for x in (3, 5, 10, 12):
        g[11][x] = "d"
        if x in down:
            g[12][x] = "d"
    if badge:
        for y, row in enumerate((".XX.", "XXXX", "XXXX", ".XX.")):
            for i, c in enumerate(row):
                if c == "X":
                    g[y][12 + i] = badge[0].upper()   # D / A / E
    return ["".join(r) for r in g]


def icon_image(frame: str = "idle", badge: str | None = None):
    """A Pillow image for pystray, carrying crisp 16/24/32/48 versions.

    pystray saves the image as an .ico itself; the extra sizes ride along in
    `encoderinfo`, which Pillow uses for that save, so Windows gets pixel-
    exact art at every DPI instead of a blurred downscale.
    """
    from PIL import Image

    rows = clawd_grid(frame, badge)
    colours = dict(_PALETTE)
    for name, rgba in _BADGES.items():
        colours[name[0].upper()] = rgba
    small = Image.new("RGBA", (16, 16), (0, 0, 0, 0))
    px = small.load()
    for y, row in enumerate(rows):
        for x, c in enumerate(row):
            if c != ".":
                px[x, y] = colours[c]
    sizes = [(16, 16), (24, 24), (32, 32), (48, 48)]
    frames = [small.resize(s, Image.Resampling.NEAREST) for s in sizes]
    big = frames[-1]
    big.encoderinfo = {"sizes": sizes, "append_images": frames[:-1]}
    return big


def available() -> bool:
    """Can a tray icon be shown here? (Not on a server without a desktop.)"""
    try:
        import pystray  # noqa: F401
        return True
    except Exception:       # pystray raises display errors, not just ImportError
        return False


# --- what the icon says about running work -----------------------------------
ACTIVE = {"crawling", "recommending", "generating", "finalizing"}
_NOTICES = {
    "crawl_done": ("수집 완료", "기사를 다 모았어요. 고를 차례예요!", "/review/{id}", "attention"),
    "recommend_done": ("AI 추천 완료", "추천을 마쳤어요. 확인해 주세요.", "/review/{id}", "attention"),
    "review_ready": ("목차 준비 완료", "분류된 목차를 확인하고 확정해 주세요.", "/review-index/{id}", "attention"),
    "done": ("클리핑 완료!", "PDF·DOCX·ZIP 파일이 준비됐어요.", "/result/{id}", "done"),
    "error": ("문제가 생겼어요", "{error}", "/progress/{id}", "error"),
}
# The same for the daily run, by how it ended.
_RUN_NOTICES = {
    "delivered": ("오늘 자동 클리핑을 마쳤어요", "기사 {count}건을 정리했어요. 눌러서 확인해 보세요.", "done"),
    "held": ("자동 클리핑을 확인해 주세요", "검수를 기다리고 있어요: {reason}", "attention"),
    "failed": ("자동 클리핑을 끝내지 못했어요", "{reason}", "error"),
}
_ACTIVE_LABEL = {"crawling": "기사 수집", "recommending": "AI 추천",
                 "generating": "클리핑 생성", "finalizing": "파일 만들기"}


def _open_path(path: Path) -> None:
    path = Path(path)
    path.mkdir(parents=True, exist_ok=True)
    if sys.platform == "win32":
        os.startfile(str(path))          # noqa: S606 - a folder the app owns
    else:
        webbrowser.open(path.resolve().as_uri())


class Tray:
    """Owns the pystray icon. Build and run it on the main thread."""

    def __init__(self, base_url: str, on_quit: Callable[[], None],
                 sessions: Callable[[], dict] | None = None,
                 daily: Callable[[], dict] | None = None):
        import pystray

        self._pystray = pystray
        self.base_url = base_url.rstrip("/")
        self._on_quit = on_quit
        self._sessions = sessions or _app_sessions
        self._daily = daily or _daily_run
        self._run: dict | None = None       # the unattended run going on now
        self._next = ""                     # when the next one is, in words
        self._newer = ""                    # a version to update to
        self._focus = "/"
        self._badge: str | None = None
        self._status = "대기 중"
        self._seen: dict[str, str] = {}
        self._frame = ("idle", None)
        self._stop = threading.Event()
        self.icon = pystray.Icon("TheBellNewsClipper", icon_image("idle"), TITLE,
                                 menu=self._menu())

    # menu ---------------------------------------------------------------
    def _menu(self):
        from app.utils import autostart
        P = self._pystray
        items = [
            P.MenuItem("클리퍼 열기", self._open, default=True),
            P.MenuItem(lambda item: f"상태: {self._status}", None, enabled=False),
            P.MenuItem(lambda item: f"다음 자동 클리핑: {self._next}", None, enabled=False,
                       visible=lambda item: bool(self._next)),
            P.MenuItem(lambda item: f"새 버전 {self._newer} 설치…", self._open_update,
                       visible=lambda item: bool(self._newer)),
            P.Menu.SEPARATOR,
            P.MenuItem("앱 폴더 열기", self._open_app_dir),
            P.MenuItem("로그 폴더 열기", self._open_logs),
        ]
        from app.clawd import companion
        if companion.possible():
            items += [P.Menu.SEPARATOR,
                      P.MenuItem(lambda item: "Clawd 들여보내기" if self._clawd_out() else "Clawd 불러내기", self._call_clawd),
                      P.MenuItem("일할 때 바탕화면에 나오기", self._toggle_clawd,
                                 checked=lambda item: clawd_prefs()["desktop"])]
        if autostart.available():
            items += [P.Menu.SEPARATOR,
                      P.MenuItem("Windows 시작 시 자동 실행", self._toggle_autostart,
                                 checked=lambda item: autostart.is_enabled())]
        items += [P.Menu.SEPARATOR, P.MenuItem("종료", self._quit)]
        return P.Menu(*items)

    def _open(self) -> None:
        path, self._focus = self._focus, "/"
        if self._badge:
            self._badge = None
            self._show_frame("idle", None)
        webbrowser.open(self.base_url + path)

    def _open_update(self) -> None:
        webbrowser.open(f"{self.base_url}/setup#update")

    def _open_app_dir(self) -> None:
        from app.utils.paths import app_dir
        _open_path(app_dir())

    def _open_logs(self) -> None:
        from app.config import settings
        _open_path(settings.LOG_DIR)

    # Clawd on the desktop (app/clawd/)
    @staticmethod
    def _clawd_out() -> bool:
        from app.clawd import companion
        return companion.is_out()

    def _call_clawd(self) -> None:
        from app.clawd import companion
        him = companion.current()
        if him is None:
            return
        if him.out():
            him.send_home()
        elif not him.call():
            self.notify("Clawd가 나오지 못했어요", "잠시 뒤에 다시 불러 주세요.")

    def _toggle_clawd(self) -> None:
        from app.clawd import companion, prefs
        prefs.save(desktop=not clawd_prefs()["desktop"])
        if companion.current():
            companion.current().changed()
        self.icon.update_menu()

    def _toggle_autostart(self) -> None:
        from app.utils import autostart
        on = not autostart.is_enabled()
        if autostart.set_enabled(on):
            self.notify("Windows 시작 시 자동 실행",
                        "켰어요. 로그인하면 트레이에서 조용히 시작해요." if on else "껐어요.")
        else:
            self.notify("설정하지 못했어요", "Windows 시작 시 실행 설정을 바꾸지 못했어요.")
        self.icon.update_menu()

    def _quit(self) -> None:
        busy = self._busy_label()
        if busy:
            from app.utils.console import message_box
            if not message_box(f"지금 '{busy}' 작업이 진행 중이에요.\n"
                               "종료하면 작업이 멈춰요. 그래도 종료할까요?", ask=True):
                return
        self._stop.set()
        try:
            self._on_quit()
        finally:
            self.icon.stop()

    # running ------------------------------------------------------------
    def notify(self, title: str, message: str) -> None:
        try:
            if getattr(self.icon, "HAS_NOTIFICATION", False):
                self.icon.notify(message[:200], title[:60])
        except Exception as e:  # a missed bubble is not worth a crash
            logger.debug(f"트레이 알림 실패: {e}")

    def run(self, hint: str | None = None) -> None:
        def setup(icon):
            icon.visible = True
            threading.Thread(target=self._watch, name="tray-watch", daemon=True).start()
            if hint:
                self.notify(TITLE, hint)

        self.icon.run(setup=setup)

    def stop(self) -> None:
        self._stop.set()
        self.icon.stop()

    def _busy_label(self) -> str | None:
        for s in list(self._sessions().values()):
            if s.status.value in ACTIVE:
                return _ACTIVE_LABEL.get(s.status.value, "작업")
        return None

    def _show_frame(self, frame: str, badge: str | None) -> None:
        if (frame, badge) != self._frame:
            self._frame = (frame, badge)
            self.icon.icon = icon_image(frame, badge)

    def poll(self, tick: int = 0) -> None:
        """Look at the sessions once: notices, icon frame, tooltip, menu."""
        snapshot = list(self._sessions().values())
        for s in snapshot:
            status = s.status.value
            prev = self._seen.get(s.session_id)
            self._seen[s.session_id] = status
            if prev is None or prev == status or status not in _NOTICES:
                continue
            title, message, path, badge = _NOTICES[status]
            message = message.format(error=(s.error or "자세한 내용은 앱에서 확인해 주세요.")[:150])
            self._focus = path.format(id=s.session_id)
            self._badge = badge
            self.notify(title, message)

        active = [s for s in snapshot if s.status.value in ACTIVE]
        if active:
            s = active[-1]
            label = s.progress.label or _ACTIVE_LABEL.get(s.status.value, "작업 중")
            pct = s.progress.percent
            status = f"{label} {pct}%" if pct else label
            self._show_frame("walk1" if tick % 2 == 0 else "walk2", None)
        elif self._run:
            pct = self._run["percent"]
            status = f"자동 클리핑 · {self._run['label']}" + (f" {pct}%" if pct else "")
            self._show_frame("walk1" if tick % 2 == 0 else "walk2", None)
        else:
            status = {"done": "완료 — 결과를 확인해 주세요",
                      "attention": "확인할 내용이 있어요",
                      "error": "문제가 생겼어요"}.get(self._badge or "", "대기 중")
            self._show_frame("happy" if self._badge == "done" else "idle", self._badge)
        if status != self._status:
            self._status = status
            title = TITLE if status == "대기 중" else f"{TITLE} — {status}"
            self.icon.title = title[:120]
            self.icon.update_menu()

    def poll_daily(self) -> None:
        """Look at the unattended run once: under way, or newly finished?"""
        seen = self._daily()
        self._run, last = seen.get("running"), seen.get("last") or {}
        if seen.get("next", "") != self._next:
            self._next = seen.get("next", "")
            self.icon.update_menu()
        finished, told = last.get("finished", ""), _remembered("told_run")
        if self._run or not finished or finished == told:
            return
        _remember(told_run=finished)
        # Another day's result is no longer news; nor, on the first look after
        # an update, is one from hours ago.
        notice = _RUN_NOTICES.get(last.get("status", ""))
        ago = datetime.now(timezone.utc) - datetime.fromisoformat(finished)
        if not notice or ago > (timedelta(hours=12) if told is not None else timedelta(minutes=30)):
            return
        title, message, self._badge = notice
        self._focus = "/"
        again = seen.get("retry", "")
        if again and last.get("repeated"):
            return                          # said so after the first failure
        self.notify(title, message.format(count=(last.get("counts") or {}).get("fetched", 0),
                                          reason=(last.get("reasons") or ["앱에서 확인해 주세요."])[0][:150])
                    + (f"\n{again}쯤 다시 해볼게요." if again else ""))

    def poll_update(self) -> None:
        """Bring up a new version once; it stays in the menu until installed."""
        from app.utils import updater
        s = updater.status()
        newer = s["latest"]["version"] if s["available"] and s["kind"] != "source" else ""
        if newer != self._newer:
            self._newer = newer
            self.icon.update_menu()
        if newer and updater.first_word(newer):
            self._focus = "/setup#update"
            self.notify("새 버전이 나왔어요", f"{newer} 버전으로 업데이트할 수 있어요. 눌러서 확인해 보세요.")

    def _watch(self) -> None:
        tick = 0
        while not self._stop.wait(0.5):
            tick += 1
            if tick % 4 == 1:
                try:
                    self.poll_daily()
                except Exception as e:
                    logger.debug(f"자동 실행 상태 확인 실패: {e}")
            if tick % 40 == 5:
                try:
                    self.poll_update()
                except Exception as e:
                    logger.debug(f"새 버전 확인 실패: {e}")
            try:
                self.poll(tick)
            except Exception as e:
                logger.debug(f"트레이 상태 갱신 실패: {e}")


def clawd_prefs() -> dict:
    from app.clawd import prefs
    return prefs.load()


def _app_sessions() -> dict:
    from app.main import sessions
    return sessions


def _daily_run() -> dict:
    """The unattended run going on now, how the last one ended, when it will be
    tried again and when the next one is."""
    from app.auto import daily, state
    now = datetime.now(daily.KST)
    coming, again = daily.next_run(now), daily.retry_at(now)
    return {"running": daily.running(), "last": state.read_status(),
            "retry": f"{again:%H:%M}" if again else "",
            "next": daily.day_words(coming, now) if coming else ""}


# --- small things to remember between starts (state/ui.json) -------------------------
def _ui_file() -> Path:
    from app.config import settings
    return Path(settings.STATE_DIR) / "ui.json"


def _ui_flags() -> dict:
    try:
        data = json.loads(_ui_file().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _remembered(key: str):
    return _ui_flags().get(key)


def _remember(**values) -> None:
    path = _ui_file()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({**_ui_flags(), **values}, ensure_ascii=False), encoding="utf-8")
    except OSError as e:
        logger.debug(f"화면 상태를 저장하지 못했습니다: {e}")


def first_time(flag: str) -> bool:
    """True the first time `flag` is asked about on this PC."""
    if _remembered(flag):
        return False
    _remember(**{flag: True})
    return True
