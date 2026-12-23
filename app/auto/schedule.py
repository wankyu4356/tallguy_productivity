"""The daily run in the Windows Task Scheduler, and whether it is on.

Two tasks, Monday to Friday: the run at the set time, and a look 50 minutes
later that it happened (which starts it when it did not).

They are registered from XML because of what a plain `schtasks /Create`
leaves in place: such a task does not start on battery power, is stopped when
the power cord comes out, and is simply skipped when the PC was off or asleep
at the set time.

Not every PC lets a program register tasks, or lets the scheduler start one.
Turning the run on therefore tries it for real, and where it does not work the
app keeps the time itself from the tray (app/auto/daily.py), which needs the
app to start with Windows.

state/schedule.json   enabled, since when (armed_at), what was registered
                      (signature), why the scheduler can't be used (error)
"""
from __future__ import annotations

import csv
import hashlib
import html
import io
import json
import re
import subprocess
import sys
import tempfile
import time
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from xml.sax.saxutils import escape
from zoneinfo import ZoneInfo

from app.auto.state import replace_file
from app.config import settings
from app.utils import autostart, procs
from app.utils.logging import get_logger
from app.utils.paths import app_dir

logger = get_logger(__name__)
KST = ZoneInfo("Asia/Seoul")

TASK_RUN = "TheBellNewsClipper 자동 클리핑"
TASK_CHECK = "TheBellNewsClipper 실행 확인"
TASK_PROBE = "TheBellNewsClipper 시험"
CHECK_DELAY_MIN = 50
SCHTASKS_TIMEOUT = 30
# A packaged copy unpacks itself first, and a virus scanner may look it over.
PROBE_SECONDS = 40

_XML = """<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo><Description>{about}</Description></RegistrationInfo>
  <Triggers><CalendarTrigger>
    <StartBoundary>{start}</StartBoundary>
    <Enabled>true</Enabled>
    <ScheduleByWeek>
      <DaysOfWeek>{days}</DaysOfWeek>
      <WeeksInterval>1</WeeksInterval>
    </ScheduleByWeek>
  </CalendarTrigger></Triggers>
  <Principals><Principal id="Author">
    <LogonType>InteractiveToken</LogonType>
    <RunLevel>LeastPrivilege</RunLevel>
  </Principal></Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <StartWhenAvailable>true</StartWhenAvailable>
    <WakeToRun>true</WakeToRun>
    <ExecutionTimeLimit>PT3H</ExecutionTimeLimit>
    <Priority>5</Priority>
  </Settings>
  <Actions Context="Author"><Exec>
    <Command>{command}</Command>
    <Arguments>{arguments}</Arguments>
    <WorkingDirectory>{folder}</WorkingDirectory>
  </Exec></Actions>
</Task>
"""
_DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")

# What the Task Scheduler reports as a task's last result, when it is about
# starting the program (0, 1 and 2 are the app's own exit codes).
_NEVER_RAN, _RUNNING = 0x41303, 0x41301
_RESULTS = {
    0x80070002: "실행 파일을 찾지 못했어요",
    0x80070003: "프로그램 폴더를 찾지 못했어요",
    0x80070005: "권한이 없어 시작하지 못했어요",
    0x800702E4: "관리자 권한이 필요하다며 시작하지 못했어요",
    0x800710E0: "그때 시작할 조건이 맞지 않았어요",
    0x00041306: "끝나기 전에 중지됐어요",
}


# --- the switch ---------------------------------------------------------------
def _path() -> Path:
    return Path(settings.STATE_DIR) / "schedule.json"


def info() -> dict:
    try:
        data = json.loads(_path().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(**changes) -> dict:
    data = {**info(), **changes}
    path = _path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    replace_file(tmp, path)
    return data


def available() -> bool:
    return sys.platform == "win32"


def enabled() -> bool:
    return bool(info().get("enabled"))


def armed_at() -> datetime | None:
    """When the run was turned on or its time changed. A time that had already
    passed that day starts counting from the next one."""
    try:
        return datetime.fromisoformat(info()["armed_at"])
    except (KeyError, TypeError, ValueError):
        return None


# --- talking to the Task Scheduler ----------------------------------------------
def _schtasks(*args: str) -> tuple[bool, str]:
    """(worked, what it printed)."""
    try:
        # CREATE_NO_WINDOW: the tray app has no console, and a console program
        # started from it would otherwise flash a window of its own.
        r = subprocess.run(["schtasks", *args], capture_output=True, timeout=SCHTASKS_TIMEOUT,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        return False, "작업 스케줄러가 응답하지 않아요"
    except OSError as e:
        return False, f"작업 스케줄러를 부르지 못했어요 ({e.strerror or type(e).__name__})"
    return r.returncode == 0, _text(r.stdout if r.returncode == 0 else r.stderr or r.stdout)


def _text(raw: bytes) -> str:
    """schtasks answers in the console's code page: cp949 on Korean Windows."""
    for encoding in ("utf-8", "oem", "cp949"):
        try:
            return raw.decode(encoding).strip()
        except (UnicodeDecodeError, LookupError):       # "oem" exists on Windows only
            continue
    return raw.decode("ascii", "replace").strip()


def _why(output: str) -> str:
    if re.search(r"access is denied|액세스가 거부|거부되었", output, re.I):
        return "이 PC의 보안 정책이 작업 등록을 막았어요"
    line = next((ln.strip() for ln in output.splitlines() if ln.strip()), "이유를 알 수 없어요")
    return re.sub(r"^(ERROR|오류)\s*:\s*", "", line)[:160]


def _registered_target(name: str = TASK_RUN) -> Path | None:
    """The copy of the app the task starts, or None when there is no task."""
    ok, xml = _schtasks("/Query", "/TN", name, "/XML")
    found = re.search(r"<Command>(.*?)</Command>", xml, re.S) if ok else None
    if not found:
        return None
    command = html.unescape(found.group(1)).strip().strip('"')
    more = re.search(r"<Arguments>(.*?)</Arguments>", xml, re.S)
    target = procs.target_of(f'"{command}" {html.unescape(more.group(1)) if more else ""}')
    mine = this_copy()
    return mine if target and str(target) == _as_printed(str(mine)) else target


def this_copy() -> Path | None:
    """The copy of the app that is running, as a task would name it."""
    return procs.target_of(procs.quoted(procs.self_command()))


def _as_printed(text: str) -> str:
    """schtasks prints a character its code page lacks as "?": a Korean folder
    name, on a Windows that is not Korean."""
    try:
        return text.encode("oem", "replace").decode("oem")
    except LookupError:                 # not Windows
        return text


# --- the tasks --------------------------------------------------------------------
def plan(run_time: str | None = None) -> list[tuple[str, str, tuple[str, ...], str]]:
    """[(task name, HH:MM, flags, description)] — what register() writes."""
    run_time = run_time or settings.AUTO_RUN_TIME
    t = datetime.strptime(run_time, "%H:%M")
    # Not past midnight: the check asks about "today".
    check = min(t + timedelta(minutes=CHECK_DELAY_MIN), t.replace(hour=23, minute=55))
    return [(TASK_RUN, run_time, ("--auto", "--scheduled"),
             "평일마다 더벨 뉴스를 클리핑합니다. (더벨 News Clipper 설정에서 켜고 끕니다)"),
            (TASK_CHECK, check.strftime("%H:%M"), ("--auto-check", "--scheduled"),
             "그날 자동 클리핑이 됐는지 확인하고, 안 됐으면 시작합니다.")]


def _days() -> str:
    """Monday to Friday, and a weekend day the team has declared a working day."""
    from app.services.business_day import _dates
    extra = {d.weekday() for d in _dates(settings.EXTRA_WORKDAYS)}
    return "".join(f"<{name}/>" for i, name in enumerate(_DAYS) if i < 5 or i in extra)


def task_xml(at: str, flags: tuple[str, ...], about: str, now: datetime | None = None) -> str:
    now = (now or datetime.now()).replace(tzinfo=None)
    start = datetime.combine(now.date(), datetime.strptime(at, "%H:%M").time())
    if start <= now:                    # never a start that is already "missed"
        start += timedelta(days=1)
    command, *rest = procs.self_command(*flags)
    return _XML.format(about=escape(about), start=start.isoformat(), days=_days(),
                       command=escape(command), arguments=escape(procs.quoted(rest)),
                       folder=escape(str(app_dir())))


def signature(run_time: str | None = None) -> str:
    """Changes when the tasks would: time, conditions, or where the app is."""
    epoch = datetime(2000, 1, 3)
    text = "".join(name + task_xml(at, flags, about, epoch) for name, at, flags, about in plan(run_time))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _create(name: str, xml: str) -> str:
    with tempfile.TemporaryDirectory(prefix="clipper-task-") as folder:
        path = Path(folder) / "task.xml"
        path.write_text(xml, encoding="utf-16")
        ok, output = _schtasks("/Create", "/F", "/TN", name, "/XML", str(path))
    return "" if ok else _why(output)


def register(run_time: str | None = None) -> str:
    """Create or replace both tasks. "" when that worked, else why not."""
    if not available():
        return "작업 스케줄러는 Windows에서만 쓸 수 있어요"
    for name, at, flags, about in plan(run_time):
        why = _create(name, task_xml(at, flags, about))
        if why:
            logger.warning(f"[예약] 등록하지 못함: {name} | {why}")
            return why
    logger.info(f"[예약] 작업 스케줄러에 등록 | 평일 {run_time or settings.AUTO_RUN_TIME}")
    return ""


def unregister() -> str:
    """Remove both tasks. "" when none is left."""
    if not available():
        return ""
    failed = ""
    for name in (TASK_RUN, TASK_CHECK):
        if _registered_target(name) is None:
            continue
        ok, output = _schtasks("/Delete", "/F", "/TN", name)
        if not ok:
            failed = failed or _why(output)
    logger.info("[예약] 작업 스케줄러에서 지움" + (f" — 실패: {failed}" if failed else ""))
    return failed


def probe() -> str:
    """Have the Task Scheduler start this app once, for real. "" when it did,
    else why not: registering a task says nothing about whether it can run."""
    token = uuid.uuid4().hex
    answer = Path(settings.STATE_DIR) / "probe.json"
    why = _create(TASK_PROBE, task_xml("03:33", ("--auto-probe", f"--token={token}"),
                                       "작업 스케줄러가 앱을 켤 수 있는지 한 번 확인하고 지웁니다."))
    if why:
        return why
    try:
        ok, output = _schtasks("/Run", "/TN", TASK_PROBE)
        if not ok:
            return _why(output)
        deadline = time.time() + PROBE_SECONDS
        while time.time() < deadline:
            time.sleep(0.3)
            try:
                if json.loads(answer.read_text(encoding="utf-8")).get("token") == token:
                    return ""
            except (OSError, ValueError):
                pass
        code = last_result(TASK_PROBE)
        return _RESULTS.get(code, "작업 스케줄러가 앱을 켜지 못했어요")
    finally:
        _schtasks("/Delete", "/F", "/TN", TASK_PROBE)
        answer.unlink(missing_ok=True)


def answer_probe(token: str) -> None:
    """The other end: --auto-probe, started by the Task Scheduler."""
    path = Path(settings.STATE_DIR) / "probe.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"token": token}), encoding="utf-8")
    replace_file(tmp, path)


def last_result(name: str = TASK_RUN) -> int | None:
    """The task's last result code, or None when there is no such task."""
    ok, output = _schtasks("/Query", "/TN", name, "/V", "/FO", "CSV", "/NH")
    if not ok:
        return None
    # By position: the column names are in the language of Windows.
    for row in csv.reader(io.StringIO(output)):
        if len(row) > 6:
            try:
                return int(row[6]) & 0xFFFFFFFF
            except ValueError:
                pass
    return None


# --- turning it on and off -----------------------------------------------------------
def turn_on(run_time: str | None = None) -> dict:
    """Register, try it, and remember; also how a new time takes effect. Where
    the scheduler can't do it, the app keeps the time itself, so it has to be
    there from sign-in on."""
    tried = enabled() and not info().get("error")       # it has started the app before
    why = register(run_time) or ("" if tried else probe())
    _save(enabled=True, armed_at=datetime.now(KST).isoformat(), error=why,
          signature=signature(run_time))
    if why:
        logger.warning(f"[예약] 작업 스케줄러를 쓸 수 없어 앱이 직접 시각을 지킵니다 | {why}")
        autostart.set_enabled(True)
    return status()


def turn_off() -> dict:
    _save(enabled=False, error="", signature="")
    unregister()        # should it fail, --scheduled sees the switch is off
    return status()


def sync() -> None:
    """When the app starts: make the registered tasks what they should be. They
    differ after an update, a move to another folder, or a changed time."""
    if not available():
        return
    data = info()
    mine, target = this_copy(), _registered_target()
    if "enabled" not in data:
        # Before 1.0 the Task Scheduler was the only one to know.
        if target is None or (target != mine and target.exists()):
            return                      # never turned on, or another copy's
        data = _save(enabled=True)
        logger.info("[예약] 전에 켜 둔 매일 자동 실행을 이어받습니다")
    if not data["enabled"]:
        return
    if target == mine and data.get("signature") == signature() and not data.get("error"):
        return
    why = register() or (probe() if data.get("error") else "")
    _save(error=why, signature=signature())
    if why:
        autostart.set_enabled(True)


def status() -> dict:
    """Asks the Task Scheduler, so it takes a moment. Pages that only need to
    know what comes next use app/auto/daily.py."""
    data = info()
    out = {"available": available(), "enabled": bool(data.get("enabled")),
           "time": settings.AUTO_RUN_TIME, "error": data.get("error", ""),
           "registered": False, "last_result": None, "problem": ""}
    if not available():
        return out
    code = last_result()
    out.update(registered=code is not None, last_result=code)
    if out["enabled"] and not out["error"]:
        out["problem"] = ("작업 스케줄러에서 사라졌어요" if code is None else _RESULTS.get(code, ""))
    return out
