"""What an unattended run has to remember between days — and between crashes.

  state.json      watermark (end of the last delivered window), key fingerprint
  ledger.json     article ids already delivered, so an overlap never repeats one
  last_run.json   outcome of the latest run (read by --auto-check)
  last_trial.json outcome of the latest trial (--dry-run)
  pending.json    a run waiting for a person to confirm it in the app
  progress.json   how far the run going on now has come
  daily.json      how often the app itself started today's run
  auto.lock       one run at a time
"""
from __future__ import annotations

import json
import os
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path

from app.config import settings
from app.models.schemas import SessionState
from app.utils.logging import get_logger

logger = get_logger(__name__)

LOCK_STALE_SECONDS = 3 * 3600


def state_dir() -> Path:
    d = Path(settings.STATE_DIR)
    d.mkdir(parents=True, exist_ok=True)
    return d


def _read(name: str, default):
    path = state_dir() / name
    for wait in (0.02, 0.05, 0.1, None):
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except PermissionError:             # Windows: being replaced right now
            if wait is None:
                return default
            time.sleep(wait)
        except (OSError, json.JSONDecodeError):
            return default


def _write(name: str, obj) -> None:
    """Write-then-rename, so a crash mid-write cannot leave half a file."""
    path = state_dir() / name
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    replace_file(tmp, path)


def replace_file(tmp: Path, path: Path) -> None:
    """os.replace, patient with Windows: a file another process is reading
    this instant cannot be replaced until it is done."""
    for wait in (0.02, 0.05, 0.1, 0.2, 0.4, None):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            if wait is None:
                tmp.unlink(missing_ok=True)
                raise
            time.sleep(wait)


# --- watermark and other small facts -------------------------------------------
def load_state() -> dict:
    return _read("state.json", {})


def save_state(**updates) -> dict:
    st = load_state()
    st.update(updates)
    _write("state.json", st)
    return st


def last_window_end() -> datetime | None:
    raw = load_state().get("last_window_end")
    try:
        return datetime.fromisoformat(raw) if raw else None
    except ValueError:
        return None


# --- ledger ----------------------------------------------------------------------
def ledger_seen(exclude_run: str = "") -> set[str]:
    """Ids delivered by earlier runs (a re-run of the same day sees its own as new)."""
    return {aid for aid, run in _read("ledger.json", {}).items() if run != exclude_run}


def ledger_add(run_date: str, ids: list[str]) -> None:
    led = _read("ledger.json", {})
    for aid in ids:
        led[aid] = run_date
    try:
        cutoff = (date.fromisoformat(run_date) - timedelta(days=settings.LEDGER_KEEP_DAYS)).isoformat()
        led = {k: v for k, v in led.items() if v >= cutoff}
    except ValueError:
        pass
    _write("ledger.json", led)


# --- last run status (dead-man's switch) ------------------------------------------
def write_status(status: dict) -> None:
    _write("last_run.json", status)


def read_status() -> dict:
    return _read("last_run.json", {})


def write_trial(status: dict) -> None:
    """How the last trial (--dry-run) ended; it is not a day's outcome."""
    _write("last_trial.json", status)


def read_trial() -> dict:
    return _read("last_trial.json", {})


# --- the run going on now -----------------------------------------------------------
def write_progress(info: dict) -> None:
    try:
        _write("progress.json", info)
    except OSError as e:                # another process is reading it: next time
        logger.debug(f"진행 상황을 쓰지 못했습니다: {e}")


def progress() -> dict | None:
    """The run going on now, or None. A file left by a run that died says nothing."""
    holder = RunLock().holder()
    if not holder:
        return None
    info = _read("progress.json", {})
    if info.get("pid") != holder.get("pid"):
        info = {}
    return {"stage": "start", "label": "준비하는 중", "detail": "", "percent": 0, **info,
            "started": float(holder.get("started") or time.time())}


def clear_progress() -> None:
    try:
        (state_dir() / "progress.json").unlink()
    except OSError:
        pass


# --- today's starts by the app's own clock (app/auto/daily.py) ---------------------
def starts(day: str) -> tuple[int, datetime | None]:
    """How often the app started the run on `day`, and when last."""
    d = _read("daily.json", {})
    if d.get("date") != day:
        return 0, None
    try:
        return int(d.get("starts", 0)), datetime.fromisoformat(d["last_start"])
    except (KeyError, TypeError, ValueError):
        return 0, None


def count_start(now: datetime) -> None:
    day = now.date().isoformat()
    _write("daily.json", {"date": day, "starts": starts(day)[0] + 1, "last_start": now.isoformat()})


# --- pending review ------------------------------------------------------------------
def save_pending(session: SessionState, meta: dict) -> None:
    _write("pending.json", {"meta": meta, "session": json.loads(session.model_dump_json())})


def load_pending() -> tuple[SessionState, dict] | None:
    raw = _read("pending.json", None)
    if not raw:
        return None
    try:
        return SessionState.model_validate(raw["session"]), raw.get("meta", {})
    except Exception as e:
        logger.warning(f"검수 대기 건을 읽지 못했습니다: {e}")
        return None


def clear_pending() -> None:
    try:
        (state_dir() / "pending.json").unlink()
    except OSError:
        pass


# --- lock ----------------------------------------------------------------------------
def _pid_alive(pid: int, since: float = 0.0) -> bool:
    """Is process `pid` running? With `since`: and was it already then — after
    a power cut and a restart the number may belong to another program."""
    if pid <= 0:
        return False
    if sys.platform == "win32":
        # os.kill(pid, 0) is CTRL_C_EVENT on Windows — never use it as a probe.
        import ctypes
        handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)   # QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        try:
            code = ctypes.c_ulong()
            ok = ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
            if not ok or code.value != 259:                                # STILL_ACTIVE
                return False
            times = [ctypes.c_ulonglong() for _ in range(4)]     # created, ended, kernel, user
            if since and ctypes.windll.kernel32.GetProcessTimes(handle, *map(ctypes.byref, times)):
                # FILETIME: tenths of a microsecond since 1601.
                return times[0].value / 1e7 - 11_644_473_600 <= since + 60
            return True
        finally:
            ctypes.windll.kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


class RunLock:
    """One unattended run at a time; a lock left by a dead process is taken over."""

    def __init__(self):
        self.path = state_dir() / "auto.lock"
        self.held = False

    def holder(self) -> dict | None:
        try:
            info = json.loads(self.path.read_text(encoding="utf-8"))
        except OSError:
            return None
        except json.JSONDecodeError:
            # Just created and not written yet, or left half-written by a crash.
            try:
                made = self.path.stat().st_mtime
            except OSError:
                return None
            return {"pid": 0, "started": made} if time.time() - made < 10 else None
        began = float(info.get("started", 0))
        if time.time() - began > LOCK_STALE_SECONDS or not _pid_alive(int(info.get("pid", 0)), began):
            return None
        return info

    def acquire(self) -> bool:
        for _ in range(2):
            try:
                fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
            except FileExistsError:
                if self.holder():
                    return False
                try:
                    self.path.unlink()          # nobody's any more
                except OSError:
                    return False
                continue
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump({"pid": os.getpid(), "started": time.time()}, f)
            self.held = True
            return True
        return False

    def release(self) -> None:
        if self.held:
            try:
                self.path.unlink()
            except OSError:
                pass
            self.held = False
