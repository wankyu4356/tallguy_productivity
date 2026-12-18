"""One copy of the app at a time.

Double-clicking the executable while it already sits in the tray should bring
up the running copy, not start a second server on another port with a second
tray icon. The first copy holds a lock (a named mutex on Windows, a locked
file elsewhere) and writes where it listens to instance.json; a later copy
finds that, opens the browser there and exits.
"""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.request
from pathlib import Path

APP_ID = "TheBellNewsClipper"
_MUTEX_NAME = "Local\\TheBellNewsClipper.app"


def _info_path() -> Path:
    from app.config import settings
    return Path(settings.STATE_DIR) / "instance.json"


class Lock:
    def __init__(self, handle):
        self._handle = handle

    def release(self) -> None:
        h, self._handle = self._handle, None
        if h is None:
            return
        try:
            if sys.platform == "win32":
                import ctypes
                ctypes.windll.kernel32.CloseHandle(ctypes.c_void_p(h))
            else:
                h.close()
        except Exception:
            pass
        try:
            info = json.loads(_info_path().read_text(encoding="utf-8"))
            if info.get("pid") == os.getpid():
                _info_path().unlink()
        except Exception:
            pass


def acquire() -> Lock | None:
    """The single-instance lock, or None when another copy holds it."""
    if sys.platform == "win32":
        import ctypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateMutexW.restype = ctypes.c_void_p
        handle = k32.CreateMutexW(None, False, _MUTEX_NAME)
        if not handle:
            return Lock(None)        # can't tell — don't block the start
        if ctypes.get_last_error() == 183:          # ERROR_ALREADY_EXISTS
            k32.CloseHandle(ctypes.c_void_p(handle))
            return None
        return Lock(handle)
    import fcntl
    path = _info_path().with_name("instance.lock")
    path.parent.mkdir(parents=True, exist_ok=True)
    fh = open(path, "w")
    try:
        fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        fh.close()
        return None
    return Lock(fh)


def publish(port: int) -> None:
    """Say where this copy listens, for the next copy to find."""
    path = _info_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"pid": os.getpid(), "port": port,
                                    "started": time.strftime("%Y-%m-%d %H:%M:%S")}),
                        encoding="utf-8")
    except OSError:
        pass


def _answers(port: int, pid: int | None) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/ping", timeout=1.5) as r:
            body = json.loads(r.read().decode("utf-8"))
        return body.get("app") == APP_ID and (pid is None or body.get("pid") == pid)
    except Exception:
        return False


def running_url(wait: float = 0.0) -> str | None:
    """The URL of the copy holding the lock, waiting up to `wait` seconds for
    it to finish starting. None if it never answers."""
    deadline = time.time() + wait
    while True:
        try:
            info = json.loads(_info_path().read_text(encoding="utf-8"))
            port, pid = int(info["port"]), info.get("pid")
            if _answers(port, pid):
                return f"http://localhost:{port}"
        except Exception:
            pass
        if time.time() >= deadline:
            return None
        time.sleep(0.5)
