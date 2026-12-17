"""What an unattended run has to remember between days — and between crashes.

  state.json      watermark (end of the last delivered window), key fingerprint
  ledger.json     article ids already delivered, so an overlap never repeats one
  last_run.json   outcome of the latest run (read by --auto-check)
  pending.json    a run waiting for a person to confirm it in the app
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
    try:
        return json.loads((state_dir() / name).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def _write(name: str, obj) -> None:
    """Write-then-rename, so a crash mid-write cannot leave half a file."""
    path = state_dir() / name
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    os.replace(tmp, path)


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
def _pid_alive(pid: int) -> bool:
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
            return bool(ok) and code.value == 259                          # STILL_ACTIVE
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
        except (OSError, json.JSONDecodeError):
            return None
        age = time.time() - float(info.get("started", 0))
        if age > LOCK_STALE_SECONDS or not _pid_alive(int(info.get("pid", 0))):
            return None
        return info

    def acquire(self) -> bool:
        if self.holder():
            return False
        self.path.write_text(json.dumps({"pid": os.getpid(), "started": time.time()}),
                             encoding="utf-8")
        self.held = True
        return True

    def release(self) -> None:
        if self.held:
            try:
                self.path.unlink()
            except OSError:
                pass
            self.held = False
