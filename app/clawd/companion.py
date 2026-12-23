"""How the app and the desktop Clawd keep in touch.

He is a program of his own (desktop.py): the same executable, started with
--clawd. What he should know stands in state/clawd_feed.json, which he looks
at several times a second. So it does not matter who started him, nobody ever
waits for him, and nothing that goes wrong with him can reach a clipping.

Companion writes there: the tray app has one, and so has an unattended run
that finds no tray app. Errand is his side of it.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Callable

from app.clawd import pet as life, prefs
from app.utils.logging import get_logger

logger = get_logger(__name__)

FEED = "clawd_feed.json"
FRESH = 90.0                # seconds: how old news may be for one who has just come
_MUTEX = "Local\\TheBellNewsClipper.clawd"

# What he calls the parts of a job that a person started in the app.
_PHASES = {"browser": "start", "login": "login", "crawl": "crawl", "detail": "crawl", "recommend": "recommend",
           "fetch": "fetch", "classify": "classify", "finalize": "build"}
_ACTIVE = {"crawling": "crawl", "recommending": "recommend", "generating": "fetch", "finalizing": "build"}
_PAGES = {"crawl_done": "/review/{id}", "recommend_done": "/review/{id}", "review_ready": "/review-index/{id}",
          "done": "/result/{id}", "error": "/progress/{id}"}


# --- the note between them -----------------------------------------------------------
def _path() -> Path:
    return prefs.folder() / FEED


def read_feed() -> dict:
    try:
        data = json.loads(_path().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_feed(feed: dict) -> bool:
    path = _path()
    tmp = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(json.dumps(feed, ensure_ascii=False), encoding="utf-8")
        for wait in (0.02, 0.05, 0.1, None):
            try:
                os.replace(tmp, path)
                return True
            except PermissionError:         # he is reading it this instant
                if wait is None:
                    raise
                time.sleep(wait)
    except OSError as e:
        logger.debug(f"[Clawd] 소식을 적지 못함 | {e}")
        tmp.unlink(missing_ok=True)
    return False


# --- is he out? ------------------------------------------------------------------------
def possible() -> bool:
    """Is there a desktop he can walk on?"""
    return sys.platform == "win32"


def take_place():
    """For him: the right to be the one and only. None when another is out."""
    if sys.platform != "win32":
        return object()
    import ctypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateMutexW.restype = ctypes.c_void_p
    handle = k32.CreateMutexW(None, False, _MUTEX)
    return None if handle and ctypes.get_last_error() == 183 else (handle or object())


def is_out() -> bool:
    """Is he on the desktop now, whoever called him?"""
    if sys.platform != "win32":
        return False
    import ctypes
    k32 = ctypes.WinDLL("kernel32")
    k32.OpenMutexW.restype = ctypes.c_void_p
    handle = k32.OpenMutexW(0x00100000, False, _MUTEX)          # SYNCHRONIZE
    if handle:
        k32.CloseHandle(ctypes.c_void_p(handle))
    return bool(handle)


# --- the app's side ----------------------------------------------------------------------
class Companion:
    """Tells him what is going on, and fetches him when there is work."""

    def __init__(self, base_url: str = "", sessions: Callable[[], dict] = dict,
                 start: Callable[[], subprocess.Popen] | None = None):
        self.base_url = base_url.rstrip("/")
        self._sessions = sessions
        self._start = start or _start
        self._process: subprocess.Popen | None = None
        self._job: dict | None = None
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._told: dict = {}

    # news ------------------------------------------------------------------------
    def _tell(self, **news) -> None:
        with self._lock:
            self._told = {**self._told, **news, "from": os.getpid()}
            _write_feed(self._told)

    def look(self) -> None:
        """What is going on right now? Called every half second."""
        job = self._work()
        if job:
            if job != self._job:
                new = self._job is None or (job["run"], job["step"]) != (self._job["run"], self._job["step"])
                self._job = job
                self._tell(job=job, end=None if new else self._told.get("end"), stop=0)
                if new:
                    self._bring(job["run"])
        elif self._job:
            before, self._job = self._job, None
            self._tell(job=None, end={"id": f"{before['run']} {before['step']}", "at": time.time(),
                                      **self._outcome(before)})

    def _work(self) -> dict | None:
        """The job under way: one started in the app, else the unattended one."""
        for s in list(self._sessions().values()):
            status = s.status.value
            if status in _ACTIVE:
                p = s.progress
                return {"run": s.session_id, "step": status, "stage": _PHASES.get(p.phase, _ACTIVE[status]),
                        "detail": p.detail[:120], "percent": p.percent,
                        "url": f"{self.base_url}/progress/{s.session_id}", "auto": False, "trial": False}
        from app.auto import state
        run = state.progress()
        if not run:
            return None
        return {"run": f"auto {run.get('pid', 0)} {run['started']:.0f}", "step": "auto", "stage": run["stage"],
                "detail": run["detail"], "percent": run["percent"], "url": self._home(),
                "auto": True, "trial": bool(run.get("dry_run")), "started": run["started"]}

    def _home(self) -> str:
        return f"{self.base_url}/" if self.base_url else ""

    def _outcome(self, job: dict) -> dict:
        """How that job ended, in his words."""
        if job["auto"]:
            from app.auto import state
            last = state.read_trial() if job["trial"] else state.read_status()
            how = {"dry_run": "trial ok"}.get(last.get("status", ""), last.get("status", ""))
            if _seconds(last.get("finished", "")) < job["started"] - 5:
                how = "skipped"             # it left nothing behind: there was nothing to do
            return {"how": how, "url": self._home(), "count": (last.get("counts") or {}).get("fetched", 0)}
        s = self._sessions().get(job["run"])
        how = s.status.value if s else "cancelled"
        if how not in _PAGES:
            return {"how": "cancelled", "url": self._home(), "count": 0}
        return {"how": how, "url": self.base_url + _PAGES[how].format(id=job["run"]),
                "count": len(s.articles if how == "crawl_done" else s.articles_with_content)}

    # him --------------------------------------------------------------------------
    def _bring(self, run: str) -> None:
        p = prefs.load()
        if p["desktop"] and p["sent_home"] != run:
            self._fetch()

    def _fetch(self) -> bool:
        if not possible() or is_out() or self._mine():
            return True
        try:
            self._process = self._start()
            return True
        except OSError as e:
            logger.info(f"[Clawd] 바탕화면에 나오지 못함 | {e}")
            return False

    def _mine(self) -> bool:
        return self._process is not None and self._process.poll() is None

    def out(self) -> bool:
        return is_out() or self._mine()

    def call(self) -> bool:
        """Out he comes, work or not."""
        self._tell(visit=time.time(), home=0, stop=0, end=None)
        return self._fetch()

    def send_home(self) -> None:
        self._tell(home=time.time(), visit=0)

    def changed(self) -> None:
        """His settings are other ones now."""
        if self.out():
            self._tell(prefs=time.time())

    # with the app -------------------------------------------------------------------
    def start(self) -> None:
        threading.Thread(target=self._watch, name="clawd", daemon=True).start()

    def _watch(self) -> None:
        while not self._stop.wait(0.5):
            try:
                self.look()
            except Exception as e:          # he is never worth a crash
                logger.debug(f"[Clawd] {type(e).__name__}: {e}")

    def finish(self) -> None:
        """An unattended run is over and its program about to end: the last
        word has to be out before that."""
        self._stop.set()
        try:
            self.look()
        except Exception as e:
            logger.debug(f"[Clawd] {type(e).__name__}: {e}")

    def close(self, patience: float = 4.0) -> None:
        """The app closes: he goes too, before the files he is made of are replaced."""
        self._stop.set()
        if not self.out():
            return
        self._tell(stop=time.time(), job=None, end=None, visit=0)
        deadline = time.time() + patience
        while self.out() and time.time() < deadline:
            time.sleep(0.1)
        if self._mine():
            self._process.kill()


def _start() -> subprocess.Popen:
    from app.utils import procs
    return procs.start(procs.self_command("--clawd"))


def _seconds(iso: str) -> float:
    from datetime import datetime
    try:
        return datetime.fromisoformat(iso).timestamp()
    except ValueError:
        return 0.0


# The one that runs in this program, for the pages and the tray to talk to.
_companion: Companion | None = None


def begin(base_url: str = "", sessions: Callable[[], dict] = dict) -> Companion:
    global _companion
    _companion = Companion(base_url, sessions)
    _companion.start()
    return _companion


def current() -> Companion | None:
    return _companion


# --- his side ---------------------------------------------------------------------------------
class Errand:
    """Reads what the app has written and passes it on to him."""

    def __init__(self, pet, clock: Callable[[], float] = time.time,
                 read: Callable[[], dict] = read_feed, alive: Callable[[int], bool] | None = None):
        self.pet, self.clock, self.read = pet, clock, read
        self.alive = alive or _alive
        self.born = clock()
        self._seen: dict = {}
        self._job: dict | None = None
        self._ended = ""
        self._called = self._sent = self._read = self.born - FRESH
        self._orphan = 0.0
        self._checked = 0.0

    def look(self) -> bool:
        """Anything new? False when he has to be gone at once."""
        feed = self.read() or self._seen
        now = self.clock()
        if feed.get("stop", 0) > self.born - 5:
            return False
        if feed != self._seen:
            self._seen = feed
            self._follow(feed)
        self._parent(feed, now)
        return True

    def _follow(self, feed: dict) -> None:
        pet, job, end = self.pet, feed.get("job"), feed.get("end")
        if (feed.get("prefs") or 0) > max(self._read, self.born):
            self._read = feed["prefs"]
            pet.refresh(prefs.load())
        called = feed.get("visit") or 0
        if called > self._called:
            self._called = called
            pet.come(visit=True)
        if job:
            new = self._job is None or (job["run"], job["step"]) != (self._job["run"], self._job["step"])
            self._job = job
            if new and not pet.dismissed(job["run"]):
                pet.come(visit=pet.visit)
            if pet.state != "gone":
                pet.work(**job)
        elif end and end["id"] != self._ended:
            self._ended, self._job = end["id"], None
            if end["at"] > self.born - FRESH:
                if pet.state == "gone" and end["how"] in life.GOOD + life.CALLS:
                    pet.come()              # it was over before he was out
                pet.end(**end)
        elif self._job:
            self._job = None
            pet.end("cancelled")
        sent = feed.get("home") or 0
        if sent > max(self._sent, self.born):
            self._sent = sent
            pet.do("go")

    def _parent(self, feed: dict, now: float) -> None:
        """The program that wrote this may have ended without a word."""
        if now - self._checked < 3:
            return
        self._checked = now
        if self.alive(int(feed.get("from") or 0)):
            self._orphan = 0.0
        elif not self._orphan:
            self._orphan = now              # perhaps another one takes over
        elif now - self._orphan > 8 and (self._job or self.pet.visit):
            self._job, self.pet.visit = None, False
            self.pet.end("parent gone")


def _alive(pid: int) -> bool:
    from app.auto import state
    return state._pid_alive(pid)
