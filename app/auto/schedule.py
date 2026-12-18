"""Register the daily run with the Windows Task Scheduler."""
from __future__ import annotations

import os
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

from app.config import settings
from app.utils.paths import app_dir, is_frozen

TASK_RUN = "TheBellNewsClipper 자동 클리핑"
TASK_CHECK = "TheBellNewsClipper 실행 확인"
CHECK_DELAY_MIN = 50


def _command(flag: str) -> str:
    if is_frozen():
        return f'"{os.path.abspath(sys.executable)}" {flag}'
    return f'"{os.path.abspath(sys.executable)}" "{app_dir() / "launcher.py"}" {flag}'


def _schtasks(*args: str) -> subprocess.CompletedProcess:
    # CREATE_NO_WINDOW: the tray app has no console, and a console program
    # started from it would otherwise flash a window of its own.
    return subprocess.run(["schtasks", *args], capture_output=True, text=True,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def status() -> dict:
    """Whether the daily tasks are registered (asked of the Task Scheduler)."""
    if sys.platform != "win32":
        return {"available": False, "installed": False, "time": settings.AUTO_RUN_TIME}
    try:
        found = {name: _schtasks("/Query", "/TN", name).returncode == 0
                 for name in (TASK_RUN, TASK_CHECK)}
    except OSError:
        found = {}
    return {"available": True, "installed": bool(found) and all(found.values()),
            "time": settings.AUTO_RUN_TIME}


def plan(run_time: str | None = None) -> list[tuple[str, str, str]]:
    """[(task name, HH:MM, command)] — what install() will register."""
    run_time = run_time or settings.AUTO_RUN_TIME
    t = datetime.strptime(run_time, "%H:%M")
    check = (t + timedelta(minutes=CHECK_DELAY_MIN)).strftime("%H:%M")
    return [(TASK_RUN, run_time, _command("--auto")),
            (TASK_CHECK, check, _command("--auto-check"))]


def install(run_time: str | None = None) -> list[str]:
    """Create/replace both tasks (Mon–Fri; holidays are skipped by the run
    itself). Returns human-readable result lines."""
    if sys.platform != "win32":
        return ["작업 스케줄러 등록은 Windows에서만 할 수 있습니다."]
    lines = []
    for name, at, cmd in plan(run_time):
        r = _schtasks("/Create", "/F", "/TN", name, "/TR", cmd,
                      "/SC", "WEEKLY", "/D", "MON,TUE,WED,THU,FRI", "/ST", at)
        ok = r.returncode == 0
        lines.append(f"{'등록' if ok else '실패'}: {name} — 평일 {at}"
                     + ("" if ok else f" | {(r.stderr or r.stdout).strip()[:200]}"))
    return lines


def uninstall() -> list[str]:
    if sys.platform != "win32":
        return ["작업 스케줄러는 Windows에서만 사용합니다."]
    lines = []
    for name in (TASK_RUN, TASK_CHECK):
        r = _schtasks("/Delete", "/F", "/TN", name)
        lines.append(f"{'삭제' if r.returncode == 0 else '없음/실패'}: {name}")
    return lines
