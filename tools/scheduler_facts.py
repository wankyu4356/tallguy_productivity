#!/usr/bin/env python3
"""What the Windows Task Scheduler does with a daily task, asked of the real one.

Run on Windows (the workflow in .github/workflows/windows.yml does). Registers
throwaway tasks, prints what comes back, and removes them again.
"""
from __future__ import annotations

import csv
import io
import os
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timedelta
from pathlib import Path

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
NAME = "TheBellNewsClipper 확인용"


def note(title: str, text: str) -> None:
    """Print, and leave an annotation on the run when GitHub is listening."""
    print(f"== {title}\n{text}\n", flush=True)
    if os.environ.get("GITHUB_ACTIONS"):
        body = text.replace("%", "%25").replace("\r", "").replace("\n", "%0A")
        print(f"::notice title={title}::{body}", flush=True)


def schtasks(*args: str) -> tuple[int, bytes, bytes]:
    r = subprocess.run(["schtasks", *args], capture_output=True, creationflags=NO_WINDOW)
    return r.returncode, r.stdout, r.stderr


def text(b: bytes) -> str:
    for enc in ("utf-8", "mbcs"):
        try:
            return b.decode(enc)
        except (UnicodeDecodeError, LookupError):
            pass
    return b.decode("ascii", "replace")


def xml(command: str, arguments: str, workdir: str, start: datetime, settings: str) -> str:
    return f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo><Description>확인용 작업</Description></RegistrationInfo>
  <Triggers><CalendarTrigger>
    <StartBoundary>{start:%Y-%m-%dT%H:%M:%S}</StartBoundary><Enabled>true</Enabled>
    <ScheduleByWeek><DaysOfWeek><Monday/><Tuesday/><Wednesday/><Thursday/><Friday/><Saturday/><Sunday/></DaysOfWeek>
    <WeeksInterval>1</WeeksInterval></ScheduleByWeek>
  </CalendarTrigger></Triggers>
  <Principals><Principal id="Author"><LogonType>InteractiveToken</LogonType><RunLevel>LeastPrivilege</RunLevel></Principal></Principals>
  <Settings>{settings}</Settings>
  <Actions Context="Author"><Exec><Command>{command}</Command><Arguments>{arguments}</Arguments>
    <WorkingDirectory>{workdir}</WorkingDirectory></Exec></Actions>
</Task>"""


PROBE = r"""
import ctypes, json, os, sys
k = ctypes.windll.kernel32
sid = ctypes.c_ulong()
k.ProcessIdToSessionId(os.getpid(), ctypes.byref(sid))
k.GetCurrentProcess.restype = ctypes.c_void_p
json.dump({"argv": sys.argv[1:], "cwd": os.getcwd(), "session": sid.value,
           "console_session": k.WTSGetActiveConsoleSessionId(),
           "priority_class": k.GetPriorityClass(ctypes.c_void_p(k.GetCurrentProcess())),
           "stdout": repr(sys.stdout)}, open(sys.argv[1], "w"))
"""


def main() -> int:
    note("Windows", f"{sys.getwindowsversion()} · {os.environ.get('USERNAME')} · {datetime.now():%Y-%m-%d %H:%M:%S}")
    folder = Path(tempfile.mkdtemp(prefix="확인 폴더 "))
    probe = folder / "probe.py"
    probe.write_text(PROBE, encoding="utf-8")

    # 1. How the app registered the daily run until now.
    rc, out, err = schtasks("/Create", "/F", "/TN", NAME, "/TR", f'"{sys.executable}" "{probe}" "{folder / "a.json"}"',
                            "/SC", "WEEKLY", "/D", "MON,TUE,WED,THU,FRI", "/ST", "10:10")
    _, x, _ = schtasks("/Query", "/TN", NAME, "/XML")
    note("1 plain /Create", f"rc={rc} {text(out)}{text(err)}\n{text(x)}")

    # 2. The same through XML, with the conditions spelled out.
    start = (datetime.now() + timedelta(days=1)).replace(hour=10, minute=10, second=0)
    settings = ("<MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>"
                "<DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>"
                "<StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>"
                "<StartWhenAvailable>true</StartWhenAvailable><WakeToRun>true</WakeToRun>"
                "<ExecutionTimeLimit>PT3H</ExecutionTimeLimit><Priority>5</Priority>")
    path = folder / "task.xml"
    path.write_text(xml(sys.executable, f'"{probe}" "{folder / "b.json"}"', str(folder), start, settings),
                    encoding="utf-16")
    rc, out, err = schtasks("/Create", "/F", "/TN", NAME, "/XML", str(path))
    _, x, _ = schtasks("/Query", "/TN", NAME, "/XML")
    note("2 /Create /XML", f"rc={rc} {text(out)}{text(err)}\n{text(x)}")

    # 3. The verbose listing: which column holds what.
    _, v, _ = schtasks("/Query", "/TN", NAME, "/V", "/FO", "CSV")
    rows = list(csv.reader(io.StringIO(text(v))))
    note("3 columns before a run", "\n".join(f"{i}: {h} = {c}" for i, (h, c) in enumerate(zip(rows[0], rows[1]))))

    # 4. Does /Run really start it, where, and at what priority?
    rc, out, err = schtasks("/Run", "/TN", NAME)
    deadline = time.time() + 40
    while time.time() < deadline and not (folder / "b.json").exists():
        time.sleep(1)
    time.sleep(1)
    got = (folder / "b.json").read_text() if (folder / "b.json").exists() else "nothing within 40 s"
    _, v, _ = schtasks("/Query", "/TN", NAME, "/V", "/FO", "CSV")
    row = list(csv.reader(io.StringIO(text(v))))[1]
    note("4 /Run", f"rc={rc} {text(out)}{text(err)}\n{got}\nnext={row[2]} status={row[3]} last={row[5]} result={row[6]}")

    # 5. A start time earlier today with StartWhenAvailable: does it run at once?
    past = datetime.now() - timedelta(minutes=30)
    path.write_text(xml(sys.executable, f'"{probe}" "{folder / "c.json"}"', str(folder), past, settings),
                    encoding="utf-16")
    schtasks("/Create", "/F", "/TN", NAME, "/XML", str(path))
    time.sleep(45)
    note("5 start time already past", "started by itself" if (folder / "c.json").exists() else "did not start within 45 s")

    # 6. A command that does not exist.
    path.write_text(xml(str(folder / "없는 파일.exe"), "--auto", str(folder), start, settings), encoding="utf-16")
    schtasks("/Create", "/F", "/TN", NAME, "/XML", str(path))
    rc, out, err = schtasks("/Run", "/TN", NAME)
    time.sleep(5)
    _, v, _ = schtasks("/Query", "/TN", NAME, "/V", "/FO", "CSV")
    row = list(csv.reader(io.StringIO(text(v))))[1]
    note("6 missing program", f"rc={rc} {text(out)}{text(err)}\nlast={row[5]} result={row[6]}")

    rc, out, err = schtasks("/Delete", "/F", "/TN", NAME)
    rc2, out2, err2 = schtasks("/Query", "/TN", NAME)
    note("7 after /Delete", f"delete rc={rc}; query rc={rc2} {text(err2)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
