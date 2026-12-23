#!/usr/bin/env python3
"""The app's whole life on a real Windows, as the workflow in
.github/workflows/windows.yml plays it: installed into a folder with Korean
and a space in its name, started, Clawd called out onto the desktop and carried
about by the mouse, the daily run turned on and started by the Task Scheduler,
updated, an update that fails, replaced while it is open, removed.

    python tools/windows_check.py build     the installer, and two later ones made up for this
    python tools/windows_check.py try       play it through; screenshots land in build/check/shots
    python tools/windows_check.py guest     install and schedule as a user who is no administrator

It changes the Windows it runs on (time zone, hosts file, a user account), so
it refuses to run anywhere but on a machine that is thrown away afterwards.
Neither thebell nor Anthropic is contacted: the hosts file sends both nowhere.
"""
from __future__ import annotations

import ctypes
import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.auto.schedule import TASK_CHECK, TASK_RUN, _as_printed  # noqa: E402
from app.clawd import art  # noqa: E402
from app.config import SECRET_FIELDS  # noqa: E402
from app.version import VERSION  # noqa: E402
from tools import licenses  # noqa: E402

NAME = "TheBellNewsClipper"
TITLE = "더벨 News Clipper"
WORK = ROOT / "build" / "check"
SHOTS = WORK / "shots"
LOGS = WORK / "logs"
LATER, BROKEN = "9.0.0", "9.0.1"
HOME = Path("C:/클리퍼 시험/더벨 앱")
EXE = HOME / f"{NAME}.exe"
SILENT = ("/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART")
BLOCKED = ("www.thebell.co.kr", "thebell.co.kr", "api.anthropic.com")
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

failed: list[str] = []


def ok(what: str, good, detail="") -> bool:
    print(("  ok    " if good else "  FAIL  ") + what + (f"\n        {detail}" if detail and not good else ""), flush=True)
    if not good:
        failed.append(what)
        if os.environ.get("GITHUB_ACTIONS"):
            text = str(detail).replace("%", "%25").replace("\r", "").replace("\n", "%0A")
            print(f"::error title={what}::{text[:3000]}", flush=True)
    return bool(good)


def now() -> datetime:
    """This Windows' clock. datetime.now() stays in the time zone that the PC
    had when this process began, and prepare() changes it."""
    t = (ctypes.c_ushort * 8)()
    ctypes.WinDLL("kernel32").GetLocalTime(t)
    year, month, _, day, hour, minute, second, _ = t
    return datetime(year, month, day, hour, minute, second)


def step(what: str) -> None:
    print(f"\n== {what}  [{now():%H:%M:%S}]", flush=True)


def until(true, seconds: float, pause: float = 0.5):
    """The first true answer within that time, else the last one."""
    end = time.time() + seconds
    while True:
        try:
            answer = true()
        except (OSError, ValueError, KeyError):
            answer = None
        if answer or time.time() > end:
            return answer
        time.sleep(pause)


def run(*command, timeout: float = 240, **more) -> int:
    """Run a program to its end and return its exit code."""
    return subprocess.run([str(c) for c in command], timeout=timeout, creationflags=NO_WINDOW,
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **more).returncode


def output(*command, timeout: float = 60) -> str:
    r = subprocess.run([str(c) for c in command], timeout=timeout, creationflags=NO_WINDOW,
                       stdin=subprocess.DEVNULL, capture_output=True)
    for encoding in ("utf-8", "oem", "mbcs"):
        try:
            return (r.stdout + r.stderr).decode(encoding)
        except (UnicodeDecodeError, LookupError):
            pass
    return (r.stdout + r.stderr).decode("ascii", "replace")


def read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


# --- building ------------------------------------------------------------------------
def patch(path: Path, pattern: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")            # keeps the byte order mark as a character
    text, n = re.subn(pattern, new, text, flags=re.M)
    assert n == 1, f"{path.name}: {pattern} found {n} times"
    path.write_text(text, encoding="utf-8", newline="")


def build() -> None:
    """The real installer, and the same app as 9.0.0 and 9.0.1, packed without
    much compression. 9.0.1 brings a file that cannot be put in its place."""
    shutil.rmtree(WORK, ignore_errors=True)
    LOGS.mkdir(parents=True)
    later = WORK / "later"
    shutil.copytree(ROOT, later, ignore=lambda folder, names: [
        n for n in names if n in ("__pycache__",) or
        (Path(folder) == ROOT and n in (".git", "build", "dist", "state", "archive", "output", "logs"))])
    patch(later / "app" / "version.py", r"^VERSION = .*$", f'VERSION = "{LATER}"')
    patch(later / "installer" / "clipper.iss", r"^Compression=.*$", "Compression=zip/3")

    began = time.time()
    builds = []
    for folder, log in ((ROOT, LOGS / "build.txt"), (later, LOGS / "build_later.txt")):
        with open(log, "wb") as f:
            builds.append((subprocess.Popen([sys.executable, "build_exe.py"], cwd=folder, stdout=f, stderr=f), log))
    for process, log in builds:
        if process.wait(1500) != 0:
            print("\n".join(log.read_text(encoding="utf-8", errors="replace").splitlines()[-60:]))
            raise SystemExit(f"{log.name}: the build failed")
    app = later / "build" / "folder" / NAME
    (app / "block.txt").write_text("in the way")
    patch(later / "app" / "version.py", r"^VERSION = .*$", f'VERSION = "{BROKEN}"')
    subprocess.run([sys.executable, "-c", "import sys, build_exe, pathlib; "
                    "build_exe.build_installer(pathlib.Path(sys.argv[1]))", str(app)], cwd=later, check=True)
    print(f"built in {time.time() - began:.0f} s")
    for path in (setup(VERSION), setup(LATER), setup(BROKEN)):
        # Without its compiler, build_exe.py makes a loose executable instead.
        ok(f"{path.name} was made", path.is_file())
        print(f"        {path.stat().st_size / 1e6:.1f} MB" if path.is_file() else "")
    fonts = [p for p in app.rglob("*") if "anthropicserif" in p.name.lower()]
    ok("the proprietary font is not in it", not fonts, fonts)
    helpers = list(app.rglob("selenium-manager"))           # the one for Windows ends in .exe
    ok("nothing for other systems is in it", not helpers, helpers)
    notice = app / "_internal" / "licenses.txt"
    notice = notice.read_text(encoding="utf-8") if notice.is_file() else ""
    print(f"        {len(notice) / 1000:.0f} KB of licences")
    missing = [name for name in ("Python 3", "anthropic ", "certifi ", "cffi ", "pystray ", "selenium ", "나눔글꼴", "Galmuri", "Sortable")
               if f"\n{name}" not in notice]
    without = re.findall(r"\n(.+)\n.*\n=+\n\n" + re.escape(licenses.NO_TEXT), notice)
    ok("the licences of what others made are", notice and not missing and not without, (missing, without))


def setup(version: str) -> Path:
    file = f"NewsClipping_Setup_{version}.exe"
    return {VERSION: ROOT / "dist" / file, LATER: WORK / "later" / "dist" / file}.get(
        version, WORK / "later" / "build" / "installer" / file)


# --- the running app ---------------------------------------------------------------------
class App:
    """The installed copy, over its own web pages."""
    process: subprocess.Popen | None = None

    @staticmethod
    def call(path: str, body: dict | None = None, timeout: float = 90):
        """(status, answer)"""
        port = read(HOME / "state" / "instance.json")["port"]
        request = urllib.request.Request(f"http://127.0.0.1:{port}{path}",
                                         data=None if body is None else json.dumps(body).encode("utf-8"),
                                         headers={"Content-Type": "application/json"})
        try:
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=timeout) as r:
                status, raw = r.status, r.read()
        except urllib.error.HTTPError as e:
            status, raw = e.code, e.read()
        try:
            return status, json.loads(raw)
        except ValueError:
            return status, raw.decode("utf-8", "replace")

    def ping(self) -> dict:
        try:
            return self.call("/api/ping", timeout=3)[1]
        except (OSError, ValueError, KeyError):
            return {}

    def open(self, *flags: str, **env: str) -> dict:
        self.process = subprocess.Popen([str(EXE), *flags], env={**os.environ, **env}, cwd=HOME)
        return until(self.ping, 60) or {}

    @staticmethod
    def quit() -> int:
        return run(EXE, "--quit", timeout=60)


app = App()


def processes() -> list[tuple[int, str]]:
    """[(process number, path)] of every copy that runs."""
    out = output("powershell", "-NoProfile", "-Command",
                 f"Get-CimInstance Win32_Process -Filter \"Name='{NAME}.exe'\" | "
                 "ForEach-Object { \"$($_.ProcessId)|$($_.CommandLine)\" }")
    return [(int(a), b) for a, _, b in (line.partition("|") for line in out.splitlines()) if a.strip().isdigit()]


def task(name: str) -> str:
    """The task's definition, "" when there is none."""
    text = output("schtasks", "/Query", "/TN", name, "/XML")
    return text if "<Task" in text else ""


def registry(key: str, name: str) -> str:
    """A value under HKEY_CURRENT_USER\\Software\\Microsoft\\Windows\\CurrentVersion."""
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Software\\Microsoft\\Windows\\CurrentVersion\\" + key) as k:
            return str(winreg.QueryValueEx(k, name)[0])
    except OSError:
        return ""


def saved_secrets() -> list[str]:
    listed = output("cmdkey", "/list")
    return [name for name in SECRET_FIELDS if f"{NAME}/{name}" in listed]


def program_files() -> dict[str, int]:
    """What the installer put there, with sizes: the program without its data."""
    return {str(p.relative_to(HOME)): p.stat().st_size for p in
            [EXE, *(HOME / "_internal").rglob("*")] if p.is_file()}


def leftovers() -> list[str]:
    return [p.name for p in HOME.iterdir() if p.name.endswith((".old", ".del", ".tmp"))] if HOME.exists() else []


# --- the windows on the screen --------------------------------------------------------------
class Screen:
    def __init__(self):
        self.u = ctypes.WinDLL("user32", use_last_error=True)
        self.u.SendMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_wchar_p]
        self.u.PostMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p]
        self.u.GetDlgItem.argtypes, self.u.GetDlgItem.restype = [ctypes.c_void_p, ctypes.c_int], ctypes.c_void_p
        self.u.SendMessageTimeoutW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_wchar_p,
                                               ctypes.c_uint, ctypes.c_uint, ctypes.c_void_p]
        self.u.GetClassNameW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int]
        for name in ("IsWindowVisible", "IsWindowEnabled", "SetForegroundWindow"):
            getattr(self.u, name).argtypes = [ctypes.c_void_p]
        self.kind = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def text(self, window) -> str:
        """Asked of the window itself: GetWindowText leaves out what is in the
        fields of other programs."""
        buffer = ctypes.create_unicode_buffer(600)
        self.u.SendMessageTimeoutW(window, 0x000D, 600, buffer, 2, 1000, None)      # WM_GETTEXT
        return buffer.value

    def cls(self, window) -> str:
        buffer = ctypes.create_unicode_buffer(200)
        self.u.GetClassNameW(window, buffer, 200)
        return buffer.value

    def windows(self, parent=None) -> list:
        """Visible windows: at the top, or inside `parent`."""
        found = []

        def one(window, _):
            if self.u.IsWindowVisible(window):
                found.append(window)
            return True
        callback = self.kind(one)
        if parent:
            self.u.EnumChildWindows(ctypes.c_void_p(parent), callback, None)
        else:
            self.u.EnumWindows(callback, None)
        return found

    def find(self, cls: str, title: str = "", seconds: float = 40):
        return until(lambda: next((w for w in self.windows() if self.cls(w) == cls and title in self.text(w)), None),
                     seconds, 0.2)

    def box(self, words: str, seconds: float = 20):
        """The message box that says this."""
        return until(lambda: next((w for w in self.windows() if self.cls(w) == "#32770" and words in self.words(w)), None),
                     seconds, 0.2)

    def button(self, window, *texts: str, seconds: float = 20):
        """The button inside `window` with one of these words on it, once it can be used."""
        return until(lambda: next((w for w in self.windows(window) if "Button" in self.cls(w) and self.u.IsWindowEnabled(w)
                                   and self.text(w).startswith(texts)), None), seconds, 0.2)

    def click(self, button) -> None:
        self.u.PostMessageW(button, 0x00F5, None, None)         # BM_CLICK

    def answer(self, box, choice: int) -> None:
        """The answer with this number (1 OK, 2 Cancel, 6 Yes, 7 No), given
        until the box is gone: one that has only just opened may not listen yet."""
        for _ in range(20):
            self.u.PostMessageW(box, 0x0111, choice, self.u.GetDlgItem(box, choice))    # WM_COMMAND
            if until(lambda: not self.u.IsWindowVisible(box), 0.5, 0.05):
                return

    def type(self, field, text: str) -> None:
        self.u.SendMessageW(field, 0x000C, None, text)          # WM_SETTEXT

    def rect(self, window) -> tuple[int, int, int, int]:
        r = (ctypes.c_long * 4)()
        self.u.GetWindowRect(ctypes.c_void_p(window), ctypes.byref(r))
        return tuple(r)

    def mouse(self, x: float, y: float, *buttons: int) -> None:
        """The real mouse: there, and then these buttons down or up."""
        self.u.SetCursorPos(round(x), round(y))
        self.u.mouse_event(1, 0, 0, 0, 0)
        for flag in buttons:
            time.sleep(0.06)
            self.u.mouse_event(flag, 0, 0, 0, 0)

    def film(self, name: str, seconds: float) -> None:
        """Everything that happens on the screen for that long, as a GIF."""
        from PIL import ImageGrab
        frames, end = [], time.time() + seconds
        while time.time() < end:
            began = time.time()
            frames.append(ImageGrab.grab().convert("P", palette=1, colors=128))
            time.sleep(max(0.0, 0.1 - (time.time() - began)))
        frames[0].save(SHOTS / f"{name}.gif", save_all=True, append_images=frames[1:],
                       duration=round(seconds * 1000 / len(frames)), loop=0)

    def words(self, window) -> str:
        return " | ".join(t for t in (self.text(w) for w in self.windows(window)) if t)

    def picture(self, name: str, window=None) -> None:
        from PIL import ImageGrab
        SHOTS.mkdir(parents=True, exist_ok=True)
        time.sleep(0.6)
        box = None
        if window:
            self.u.SetForegroundWindow(window)
            time.sleep(0.3)
            box = self.rect(window)
        try:
            ImageGrab.grab(box, all_screens=True).save(SHOTS / f"{name}.png")
        except OSError as e:
            print(f"        no picture of {name}: {e}")


# --- playing it through --------------------------------------------------------------------------
def prepare() -> None:
    step("this Windows")
    run("tzutil", "/s", "Korea Standard Time")
    hosts = Path(os.environ["SystemRoot"]) / "System32" / "drivers" / "etc" / "hosts"
    text = hosts.read_text(encoding="utf-8", errors="replace")
    if BLOCKED[0] not in text:
        hosts.write_text(text + "\n" + "".join(f"127.0.0.1 {name}\n" for name in BLOCKED), encoding="utf-8")
    run("ipconfig", "/flushdns")
    import socket
    where = {name: socket.gethostbyname(name) for name in BLOCKED}
    if not ok("thebell and Anthropic are out of reach", set(where.values()) == {"127.0.0.1"}, where):
        raise SystemExit("not going on: this would reach the real sites")
    print(f"  {sys.getwindowsversion()} · {os.environ.get('USERNAME')} · {now():%Y-%m-%d %a %H:%M}")
    for folder in (SHOTS, LOGS):
        folder.mkdir(parents=True, exist_ok=True)


def install() -> None:
    step("installing, without questions, into a folder with Korean and a space")
    began = time.time()
    code = run(setup(VERSION), *SILENT, f"/DIR={HOME}", f"/LOG={LOGS / 'install.txt'}")
    ok("the installer says it worked", code == 0, f"exit code {code}")
    ok("the program is there", EXE.is_file() and (HOME / "_internal").is_dir())
    print(f"        {time.time() - began:.0f} s, {sum(program_files().values()) / 1e6:.0f} MB")
    menu = Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs"
    ok("start menu entries", all((menu / f"{TITLE}{x}.lnk").is_file() for x in ("", " 업데이트")),
       sorted(p.name for p in menu.iterdir()))
    listed = registry(r"Uninstall\{A4A81F85-3136-4065-A11B-A315E39AA9CD}_is1", "InstallLocation")
    ok("Windows lists it under installed apps", listed.rstrip("\\") == str(HOME), listed)
    ok("starts with Windows", registry("Run", NAME) == f'"{EXE}" --background', registry("Run", NAME))
    ok("an unattended installation opens nothing", not processes(), processes())


def first_start() -> None:
    step("the first start")
    # So that the daily run is meant to happen whatever day this is.
    days = ",".join(f"{now() + timedelta(days=i):%Y-%m-%d}" for i in (0, 1))
    (HOME / ".env").write_text(f"EXTRA_WORKDAYS={days}\n", encoding="utf-8")
    began = time.time()
    ping = app.open("--background")
    ok("the app answers", ping.get("version") == VERSION, ping or tail())
    print(f"        after {time.time() - began:.1f} s")
    ok("it is one process in the tray", len(processes()) == 1, processes())
    status, page = app.call("/setup?wizard=1")
    ok("the first page is there", status == 200 and "Claude" in page, status)
    ok("a second start only points at the first", run(EXE, "--background", timeout=60) == 0 and len(processes()) == 1, processes())

    status, answer = app.call("/api/setup", {"ANTHROPIC_API_KEY": "sk-ant-api03-" + "x" * 30, "ONBOARDED": True})
    ok("settings are saved", status == 200 and answer["configured"], answer)
    env = (HOME / ".env").read_text(encoding="utf-8")
    ok("the key is in the Windows credential store, not in the file",
       saved_secrets() == ["ANTHROPIC_API_KEY"] and "sk-ant" not in env and days in env, (saved_secrets(), env))
    warm = until(lambda: re.search(r"Browser warm-up (complete|failed)[^\n]*", logs()), 90)
    ok("the app can drive Edge here", warm and warm.group(1) == "complete", warm and warm.group(0))
    status, view = app.call("/api/update/status")
    ok("it knows it was installed", view["kind"] == "installed", view)
    status, notice = app.call("/licenses")
    ok("the licences can be read in it", status == 200 and "pystray" in str(notice) and "/licenses" in app.call("/setup")[1], status)


def desktop_clawd() -> None:
    """Called out, carried about by the real mouse, at work, and gone again."""
    step("Clawd on the desktop")
    screen, state = Screen(), HOME / "state"
    screen.u.SystemParametersInfoW(0x1043, 0, ctypes.c_void_p(1), 3)    # animations on, as on people's PCs

    def him(seconds: float = 0.0):
        return screen.find("Clawd0", seconds=seconds)

    def at() -> tuple[float, float, float]:
        """His middle, his feet, and how big he is."""
        left, top, right, _ = screen.rect(him())
        px = (right - left) / art.W
        return left + (art.BX + art.BODY_W / 2) * px, top + (art.BY + art.BODY_H) * px, px

    def settled() -> tuple[float, float, float]:
        """Where he is once he has come to rest on his feet."""
        def low():
            y = at()[1]
            time.sleep(0.25)
            return abs(at()[1] - y) < 1
        time.sleep(0.4)
        until(lambda: low() and low(), 15, 0.05)
        return at()

    def carry(x: float, y: float) -> tuple[float, float, float]:
        """Taken by the body, up to there; still in the hand."""
        x0, feet, px = at()
        y0 = feet - 5 * px
        screen.mouse(x0, y0, 2)                                         # left button down
        for i in range(1, 16):
            screen.mouse(x0 + (x - x0) * i / 15, y0 + (y - y0) * i / 15)
            time.sleep(0.03)
        time.sleep(0.4)
        return at()

    def used() -> float:
        """The processor time he has had so far, in seconds."""
        k32 = ctypes.WinDLL("kernel32")
        k32.OpenProcess.restype = ctypes.c_void_p
        handle = ctypes.c_void_p(k32.OpenProcess(0x1000, False, next((n for n, line in processes() if "--clawd" in line), 0)))
        times = [ctypes.c_ulonglong() for _ in range(4)]                # began, ended, kernel, user
        k32.GetProcessTimes(handle, *map(ctypes.byref, times))
        k32.CloseHandle(handle)
        return (times[2].value + times[3].value) / 1e7

    status, view = app.call("/api/clawd")
    ok("he could come, and has not yet", view.get("possible") and not view["out"] and not him(), view)
    began = time.time()
    status, view = app.call("/api/clawd/call", {})
    ok("he comes when he is called", view.get("out") and him(25), (view, processes(), tail()))
    print(f"        after {time.time() - began:.1f} s")
    screen.film("clawd_1_comes", 9)
    ok("as a program of his own, without a window in the taskbar", len(processes()) == 2, processes())
    bottom = settled()[1]

    held = carry(300, 300)
    ok("he hangs on the mouse that took him", abs(held[0] - 300) < 40 and abs(held[1] - 300) < 90, held)
    screen.picture("clawd_2_carried")
    screen.mouse(300, 300, 4)                                           # and up
    x, y, _ = settled()
    ok("put down, he stands there", abs(x - 300) < 160 and abs(y - bottom) < 3, (x, y, bottom))

    paper = subprocess.Popen([sys.executable, "-c", "import ctypes; ctypes.windll.user32.MessageBoxW(0, 'x', '보고서', 0x40000)"])
    window = screen.find("#32770", "보고서", 20)
    screen.u.SetWindowPos(ctypes.c_void_p(window), None, 380, 420, 430, 190, 0x0014)
    top = screen.rect(window)[1]
    carry(600, top - 90)
    screen.mouse(600, top - 90, 4)
    x, y, _ = settled()
    ok("he can stand on a window", abs(y - top) < 4, (x, y, screen.rect(window)))
    screen.picture("clawd_3_on_a_window")
    for i in range(1, 13):
        screen.u.SetWindowPos(ctypes.c_void_p(window), None, 380 - i * 8, 420 + i * 6, 0, 0, 0x0015)
        time.sleep(0.04)
    time.sleep(0.5)
    ok("and rides along when it is moved", abs(at()[1] - screen.rect(window)[1]) < 4, (at(), screen.rect(window)))
    paper.kill()
    ok("when it closes he is back on the ground", abs(settled()[1] - bottom) < 3, (at(), bottom))

    x, y, px = at()
    screen.mouse(x, y - 5 * px, 8, 16)                                  # the right button
    ok("he has a menu", screen.find("#32768", seconds=6), shown(screen))
    screen.picture("clawd_4_menu")
    screen.u.keybd_event(0x1B, 0, 0, 0)                                 # Esc
    screen.u.keybd_event(0x1B, 0, 2, 0)
    until(lambda: not screen.find("#32768", seconds=0), 5)
    status, view = app.call("/api/clawd/call", {"home": True})
    screen.film("clawd_5_goes", 7)
    ok("sent home, he goes", until(lambda: not him() and len(processes()) == 1, 20), processes())

    # A run that only looks like one: the notes an unattended run leaves.
    def note(name: str, content: dict) -> None:
        (state / "note.tmp").write_text(json.dumps(content, ensure_ascii=False), encoding="utf-8")
        until(lambda: os.replace(state / "note.tmp", state / name) is None, 3, 0.05)

    note("auto.lock", {"pid": os.getpid(), "started": time.time()})
    note("progress.json", {"pid": os.getpid(), "stage": "crawl", "label": "", "detail": "Deal - 인수", "percent": 20})
    ok("he comes by himself when there is work", him(25), (processes(), tail()))
    before, began = used(), time.time()
    screen.film("clawd_6_works", 12)
    share = (used() - before) / (time.time() - began) * 100
    print(f"        {share:.1f} % of one processor while he works")
    ok("he costs the computer next to nothing", 0 < share < 25, share)
    note("progress.json", {"pid": os.getpid(), "stage": "classify", "label": "", "detail": "", "percent": 88})
    screen.film("clawd_7_sorts", 6)
    note("last_run.json", {"status": "delivered", "finished": now().astimezone().isoformat(), "counts": {"fetched": 14}})
    (state / "auto.lock").unlink()
    (state / "progress.json").unlink()
    screen.film("clawd_8_done", 14)
    ok("and goes when it is done", until(lambda: not him() and len(processes()) == 1, 30), processes())
    (state / "last_run.json").unlink()

    app.call("/api/clawd/call", {})
    ok("out once more", him(25), processes())
    ok("when the app closes he leaves with it", app.quit() == 0 and until(lambda: not processes(), 20), processes())
    said = "\n".join(p.read_text("utf-8", "replace")[-1500:] for p in (HOME / "logs").glob("clawd*.log"))
    ok("nothing went wrong with him", not said.strip(), said)
    ok("the app is back", app.open("--background"), tail())


def batch_files() -> None:
    """From a folder of their own they have to find the installed app."""
    step("the batch files for the daily run")
    folder = WORK / "배치 파일"
    folder.mkdir(exist_ok=True)
    for path in ROOT.glob("자동실행_*.bat"):
        shutil.copy(path, folder)
    said = output("cmd", "/c", folder / "자동실행_등록.bat", "10:20", timeout=150)
    xml = task(TASK_RUN)
    ok("one registers the installed app", "T10:20:00" in xml and _as_printed(str(EXE)) in xml, said[-1500:] + xml[:900])
    said = output("cmd", "/c", folder / "자동실행_해제.bat", timeout=90)
    ok("another takes it back", not task(TASK_RUN) and not task(TASK_CHECK), said[-1500:])


def daily_run() -> None:
    step("the daily run, started by the Task Scheduler")
    at = now() + timedelta(minutes=2, seconds=45)
    began = time.time()
    status, view = app.call("/api/setup/schedule", {"enabled": True, "time": f"{at:%H:%M}"})
    print(f"        turned on for {at:%H:%M} in {time.time() - began:.0f} s: "
          + json.dumps(view, ensure_ascii=False)[:700])
    ok("both tasks are registered, and the scheduler was able to start the app",
       status == 200 and view["registered"] and not view["problem"] and not schedule_file().get("error"), (view, schedule_file()))
    for name in (TASK_RUN, TASK_CHECK):
        xml = task(name)
        ok(f"{name}: also on battery, also late, also asleep", all(x in xml for x in (
            "<DisallowStartIfOnBatteries>false", "<StopIfGoingOnBatteries>false", "<StartWhenAvailable>true",
            "<WakeToRun>true", _as_printed(str(EXE)))), xml)
    ok("the app closes when asked", app.quit() == 0 and until(lambda: not processes(), 20), processes())

    print(f"        waiting for {at:%H:%M}", flush=True)
    result = until(lambda: read(HOME / "state" / "last_run.json"), (at - now()).total_seconds() + 90, 2) or {}
    ok("the run started by itself at the set time", result, output("schtasks", "/Query", "/TN", TASK_RUN, "/V", "/FO", "LIST"))
    print("        " + json.dumps(result, ensure_ascii=False)[:700])
    screen = Screen()
    if ok("Clawd came out to say how it went", screen.find("Clawd0", seconds=25), processes()):
        time.sleep(4)
        screen.picture("clawd_9_failed")
    # The site itself is out of reach here as well (see prepare), and it may say so.
    reasons = " · ".join(result.get("reasons", []))
    ok("it got as far as the missing thebell account, with the settings it was given",
       result.get("status") == "failed" and "더벨 계정" in reasons and "API 키" not in reasons, result)
    ping = until(app.ping, 60)
    ok("the app is in the tray afterwards, to say so", ping, processes())
    until(lambda: "Running" not in output("schtasks", "/Query", "/TN", TASK_RUN, "/FO", "LIST"), 30)
    time.sleep(12)
    ok("and stays there when the task has ended", app.ping(), processes())
    status, view = app.call("/api/setup/schedule")
    ok("the page tells how it went", "더벨 계정" in json.dumps(view, ensure_ascii=False), view)
    print("        " + json.dumps(view, ensure_ascii=False)[:700])


def schedule_file() -> dict:
    try:
        return read(HOME / "state" / "schedule.json")
    except (OSError, ValueError):
        return {}


class Releases(SimpleHTTPRequestHandler):
    """The project's release page, on this PC."""
    offers: list[str] = []
    asked = 0

    def do_GET(self):
        host = f"http://127.0.0.1:{self.server.server_port}/"
        if self.path == "/releases.json":
            Releases.asked += 1
            body = json.dumps([{"tag_name": f"v{v}", "body": "- 시험용 새 버전", "published_at": "2026-01-01T00:00:00Z",
                                "assets": [{"name": setup(v).name, "state": "uploaded", "size": setup(v).stat().st_size,
                                            "digest": "sha256:" + hashlib.sha256(setup(v).read_bytes()).hexdigest(),
                                            "browser_download_url": host + setup(v).name}]}
                               for v in self.offers]).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            return self.wfile.write(body)
        for v in self.offers:
            if self.path == f"/{setup(v).name}":
                self.send_response(200)
                self.send_header("Content-Length", str(setup(v).stat().st_size))
                self.end_headers()
                with open(setup(v), "rb") as f:
                    return shutil.copyfileobj(f, self.wfile)
        self.send_error(404)

    def log_message(self, *args):
        pass


def updates() -> None:
    step("an update, from the button to the new version")
    server = ThreadingHTTPServer(("127.0.0.1", 0), Releases)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    source = f"http://127.0.0.1:{server.server_port}/releases.json"
    app.quit()
    until(lambda: not processes(), 20)
    before = app.open("--background", CLIPPER_UPDATE_SOURCE=source)
    port = read(HOME / "state" / "instance.json")["port"]
    data = keep_an_eye_on_data()

    Releases.offers = [LATER]
    app.call("/api/clawd/call", {})                 # he is made of the same files
    ok("Clawd is out", until(lambda: len(processes()) == 2, 20), processes())
    after = update_to(LATER, before)
    ok("the new version runs", after.get("version") == LATER and after.get("pid") != before.get("pid"), after or tail())
    ok("where the open pages look for it", read(HOME / "state" / "instance.json")["port"] == port)
    ok("settings and records are untouched", data() == [], data())
    ok("nothing is left over", not leftovers() and not list((HOME / "state" / "update").glob("*.exe")),
       (leftovers(), list((HOME / "state" / "update").iterdir())))
    status, view = app.call("/api/update/status")
    ok("it says it was updated", view["last"]["ok"] and view["last"]["from"] == VERSION and not view["available"], view)
    ok("it opens without setting up again", "wizard" not in str(app.call("/")[1])[:300])
    app.call("/api/setup/schedule", {"enabled": False})
    ok("turned off, the tasks are gone", not task(TASK_RUN) and not task(TASK_CHECK))
    status, view = app.call("/api/setup/schedule", {"enabled": True, "time": "10:10"})
    ok("the scheduler can start the new version", view["registered"] and not schedule_file().get("error"), (view, schedule_file()))

    step("an update that fails")
    (HOME / "block.txt" / "x").mkdir(parents=True)
    before, files, data = app.ping(), program_files(), keep_an_eye_on_data()
    Releases.offers = [LATER, BROKEN]
    after = update_to(BROKEN, before)
    ok("the version from before runs again", after.get("version") == LATER and after.get("pid") != before.get("pid"), after or tail())
    ok("with every one of its files", program_files() == files,
       sorted(set(program_files().items()) ^ set(files.items()))[:10])
    status, view = app.call("/api/update/status")
    ok("and says that it did not work", view["last"]["ok"] is False and view["last"]["to"] == BROKEN, view["last"])
    ok("settings and records are untouched", data() == [], data())
    ok("nothing is left over", not leftovers(), leftovers())
    shutil.rmtree(HOME / "block.txt")
    server.shutdown()


def update_to(version: str, before: dict) -> dict:
    """Press the button; the answer of the app that runs afterwards."""
    status, view = app.call("/api/update/check", {})
    ok(f"finds {version}", view.get("available") and view["latest"]["version"] == version, view)
    began = time.time()
    status, view = app.call("/api/update/install", {"version": version})
    ok("starts at once", status == 200 and view["job"]["stage"] in ("download", "install"), view)
    until(lambda: app.ping().get("pid") not in (before.get("pid"), None), 240)
    print(f"        {time.time() - began:.0f} s from the button to the app being back")
    time.sleep(2)
    return app.ping()


def keep_an_eye_on_data():
    """A function that names what is missing or changed since now."""
    (HOME / "archive" / "2026-01-02").mkdir(parents=True, exist_ok=True)
    (HOME / "archive" / "2026-01-02" / "보고서.pdf").write_bytes(b"%PDF")
    (HOME / "state" / "watchlist.json").write_text('{"companies": []}', encoding="utf-8")
    names = [n for n in (".env", "archive/2026-01-02/보고서.pdf", "state/watchlist.json", "state/last_run.json")
             if (HOME / n).exists()]
    was = {n: (HOME / n).read_bytes() for n in names}

    def changed() -> list[str]:
        now = [n for n in names if not (HOME / n).is_file() or (HOME / n).read_bytes() != was[n]]
        return now + ([] if saved_secrets() == ["ANTHROPIC_API_KEY"] else ["the saved key"])
    return changed


def replaced_by_hand() -> None:
    step("running the installer over the open app")
    ok("the app is open", app.ping().get("version") == LATER)
    app.call("/api/clawd/call", {})
    ok("and Clawd is out", until(lambda: len(processes()) == 2, 20), processes())
    code = run(setup(VERSION), *SILENT, f"/DIR={HOME}", f"/LOG={LOGS / 'over_open.txt'}")
    ok("it is closed and replaced", code == 0 and not processes(), (code, processes()))
    ping = app.open("--background")
    ok("the other version runs", ping.get("version") == VERSION, ping or tail())

    step("with one of its files in use")
    app.quit()
    until(lambda: not processes(), 20)
    files = program_files()
    with open(HOME / "_internal" / "base_library.zip", "rb"):
        code = run(setup(LATER), *SILENT, f"/DIR={HOME}", f"/LOG={LOGS / 'in_use.txt'}")
    ok("the installer gives up", code == 7, f"exit code {code}")
    ok("and changes nothing", program_files() == files and not leftovers(), leftovers())


def removed() -> None:
    step("removing it, without questions")
    uninstaller = next(HOME.glob("unins*.exe"))
    ping = app.open("--background")
    app.call("/api/clawd/call", {})
    until(lambda: len(processes()) == 2, 20)
    code = run(uninstaller, *SILENT, f"/LOG={LOGS / 'uninstall.txt'}")
    until(lambda: not uninstaller.exists(), 40)
    ok("the open app is closed", ping and not processes(), (code, processes()))
    ok("the program is gone", not EXE.exists() and not (HOME / "_internal").exists())
    ok("the tasks and the start with Windows are gone", not task(TASK_RUN) and not task(TASK_CHECK)
       and not registry("Run", NAME), registry("Run", NAME))
    ok("settings, records and reports are still there",
       all((HOME / n).is_file() for n in (".env", "state/watchlist.json", "archive/2026-01-02/보고서.pdf"))
       and saved_secrets() == ["ANTHROPIC_API_KEY"], (sorted(p.name for p in HOME.iterdir()), saved_secrets()))


def by_hand() -> None:
    """Every page of the wizard, clicked through."""
    screen = Screen()
    place = Path("C:/고른 폴더/클리퍼")
    step("the wizard, by hand, into a folder of one's own choice")
    process = subprocess.Popen([str(setup(VERSION)), f"/LOG={LOGS / 'by_hand.txt'}"])
    wizard = screen.find("TWizardForm")
    if not ok("it opens", wizard, shown(screen)):
        return process.kill()
    screen.picture("1_welcome", wizard)
    print("        " + screen.words(wizard)[:600])
    screen.click(screen.button(wizard, "다음"))
    field = until(lambda: next((w for w in screen.windows(wizard) if "Edit" in screen.cls(w)), None), 10)
    ok("it asks where to install", field and "Programs" in screen.text(field), screen.words(wizard))
    screen.picture("2_folder", wizard)
    screen.type(field, "C:\\Windows\\클리퍼")
    screen.click(screen.button(wizard, "다음"))
    box = screen.box("지키는 폴더", 10)
    if ok("a folder of Windows is refused", box, shown(screen)):
        screen.picture("3_refused", box)
        screen.answer(box, 1 if screen.u.GetDlgItem(box, 1) else 2)
    screen.type(field, str(place))
    screen.click(screen.button(wizard, "다음"))
    install_button = screen.button(wizard, "설치")
    ok("it offers the short cuts, then installs", install_button, screen.words(wizard))
    screen.picture("4_tasks", wizard)
    screen.click(install_button)
    time.sleep(2.5)
    screen.picture("5_installing", wizard)
    done = screen.button(wizard, "마침", "완료", seconds=120)
    ok("it finishes", done, screen.words(wizard))
    screen.picture("6_finished", wizard)
    print("        " + screen.words(wizard)[:600])
    screen.click(done)
    ok("the program is in the chosen folder", (place / f"{NAME}.exe").is_file())
    global HOME, EXE
    earlier, HOME, EXE = HOME, place, place / f"{NAME}.exe"
    ping = until(app.ping, 60)
    ok("and opens", ping, processes())
    hint = place / "state" / "older_copy.txt"
    print(f"        the earlier copy it knows of: {hint.read_text(encoding='utf-8').strip() if hint.exists() else 'none'}")
    time.sleep(6)
    screen.picture("7_opened")
    app.call("/api/setup/schedule", {"enabled": True, "time": "10:10"})

    step("removing it by hand, settings and records too")
    theirs = place / "logs" / "내 메모.txt"
    theirs.write_text("not the app's", encoding="utf-8")
    process = subprocess.Popen([str(next(place.glob("unins*.exe")))])
    box = screen.box("제거할까요")
    ok("it asks first", box, shown(screen))
    ok("and the app is still open until that is answered", app.ping())
    if box:
        screen.picture("8_uninstall", box)
        screen.answer(box, 6)
    box = screen.box("켜져 있어요")
    if ok("it says that the app is open", box, shown(screen)):
        screen.answer(box, 1)
    box = screen.box("설정과 기록", 60)
    if ok("it asks about the settings and records", box, shown(screen)):
        screen.picture("9_settings_too", box)
        screen.answer(box, 6)
    box = screen.box("제거했어요", 90)
    if ok("it says that it is done", box, shown(screen)):
        screen.picture("10_removed", box)
        screen.answer(box, 1 if screen.u.GetDlgItem(box, 1) else 2)

    def left() -> list[Path]:
        return [p for p in place.rglob("*") if p.is_file()]
    until(lambda: left() == [theirs], 30)
    ok("nothing of it is left, only the one file that is not the app's",
       left() == [theirs] and not saved_secrets() and not task(TASK_RUN), (left()[:20], saved_secrets(), task(TASK_RUN)[:200]))
    ok("the reports of the earlier copy are", (earlier / "archive/2026-01-02/보고서.pdf").is_file())


def shown(screen: Screen) -> str:
    """What is on the screen instead."""
    return "\n".join(f"{screen.cls(w)}: {screen.text(w)} | {screen.words(w)[:200]}" for w in screen.windows())


def logs() -> str:
    return "\n".join(p.read_text(encoding="utf-8", errors="replace") for p in sorted((HOME / "logs").glob("*.log")))


def tail() -> str:
    return "\n".join(logs().splitlines()[-25:])


def collect() -> None:
    """The logs of the app, for the workflow to keep."""
    for folder in (Path("C:/클리퍼 시험/더벨 앱"), Path("C:/고른 폴더/클리퍼")):
        for path in (folder / "logs").glob("*") if (folder / "logs").exists() else []:
            shutil.copy(path, LOGS / f"{folder.name}_{path.name}")


# --- as somebody without administrator rights -------------------------------------------------------
def guest() -> None:
    """Setup.exe and the schedule as an ordinary user. That user is not signed
    in at the screen, so the scheduler can't start the app for them here; what
    counts is that they may register the task."""
    user, password = "clipperguest", secrets.token_urlsafe(18) + "aA1!"
    public = Path("C:/Users/Public/clipper")
    step("as an ordinary user")
    shutil.rmtree(public, ignore_errors=True)
    public.mkdir(parents=True)
    shutil.copy(setup(VERSION), public / "setup.exe")

    # PowerShell 7, which runs the workflow's steps, leaves its own module path
    # behind, and Windows PowerShell can't load anything from there.
    env = {k: v for k, v in os.environ.items() if k.upper() != "PSMODULEPATH"} | {"GUEST_PW": password}

    def powershell(script: str, timeout: float = 240) -> str:
        r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", "-"],
                           input=script.encode("utf-8"), capture_output=True, timeout=timeout,
                           env=env, creationflags=NO_WINDOW)
        return (r.stdout + r.stderr).decode("utf-8", "replace").replace(password, "***").strip()

    account = ("$pw = ConvertTo-SecureString $env:GUEST_PW -AsPlainText -Force\n"
               f"$cred = New-Object System.Management.Automation.PSCredential('{user}', $pw)\n")
    print("  " + powershell(account + f"New-LocalUser {user} -Password $pw | Out-Null\n"
                            f"Add-LocalGroupMember -SID S-1-5-32-545 -Member {user} -ErrorAction SilentlyContinue\n"
                            f"icacls '{public}' /grant '{user}:(OI)(CI)M' | Out-Null\n"
                            f"(Get-LocalGroupMember -SID S-1-5-32-544).Name -join ', '"))

    def as_guest(program: Path, arguments: str) -> str:
        return powershell(account + f"$p = Start-Process -FilePath '{program}' -ArgumentList '{arguments}' -Credential $cred "
                          f"-LoadUserProfile -WorkingDirectory '{public}' -Wait -PassThru\n\"exit code $($p.ExitCode)\"")

    said = as_guest(public / "setup.exe", f"/SILENT /SUPPRESSMSGBOXES /NORESTART /LOG={public}\\setup.txt")
    home = Path(f"C:/Users/{user}/AppData/Local/Programs/{NAME}")
    ok("installs without administrator rights", "exit code 0" in said and (home / f"{NAME}.exe").is_file(), said)
    said = as_guest(home / f"{NAME}.exe", "--install-schedule --time 10:20")
    state = until(lambda: read(home / "state" / "schedule.json"), 10) or {}
    xml = task(TASK_RUN)
    print("  " + said + "\n  " + json.dumps(state, ensure_ascii=False) + "\n  task: " + (xml[:1500] or "none"))
    ok("may register the daily run", str(home / f"{NAME}.exe").lower() in xml.lower(), (said, state))
    said = as_guest(next(home.glob("unins*.exe"), home / "unins000.exe"), "/SILENT /SUPPRESSMSGBOXES")
    until(lambda: not (home / f"{NAME}.exe").exists(), 40)
    ok("removes it again", not (home / f"{NAME}.exe").exists() and not task(TASK_RUN), said)
    for path in public.glob("*.txt"):
        shutil.copy(path, LOGS / f"guest_{path.name}")
    print("  " + powershell(f"Remove-LocalUser {user}"))


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    if sys.platform != "win32" or not (os.environ.get("GITHUB_ACTIONS") or os.environ.get("CLIPPER_THROWAWAY_PC")):
        print(__doc__)
        return 2
    what = sys.argv[1:] or ["build", "try", "guest"]
    parts = {"build": [build], "guest": [prepare, guest],
             "try": [prepare, install, first_start, desktop_clawd, batch_files, daily_run, updates, replaced_by_hand, removed, by_hand]}
    only = [w for w in what if w not in parts]          # single steps, by name
    for part in [f for w in what if w in parts for f in parts[w]] + [globals()[w] for w in only]:
        try:
            part()
        except Exception as e:
            import traceback
            traceback.print_exc()
            ok(f"{part.__name__} went through", False, f"{type(e).__name__}: {e}")
            if part in (build, install):
                break
    collect()
    print(f"\n{len(failed)} failed" + "".join(f"\n  - {f}" for f in failed))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
