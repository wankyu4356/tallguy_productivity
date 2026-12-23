"""Standard streams for a program that usually runs without a console.

The packaged app is a windowed executable (it lives in the system tray), and
from source 실행.bat starts it with pythonw. Either way sys.stdout and
sys.stderr start out as None, and the first print() or traceback from a
library would go nowhere or crash. This module gives them somewhere to go:

* the tray app: a log file next to the daily logs;
* command-line flags (--auto-status, --auto --dry-run, ...) run from a
  batch file: the console of the cmd.exe that started us, so the output
  shows up where the person is looking.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path


def has_console() -> bool:
    return sys.stdout is not None and sys.stderr is not None


def _ancestor_pids(limit: int = 4) -> list[int]:
    """Parent, grandparent, ... of this process (Windows only).

    A one-file PyInstaller executable runs as two processes: the bootloader,
    which unpacks the bundle, and the Python child that runs this code. The
    bootloader has no console of its own, so the console worth borrowing is
    usually the grandparent's (the cmd.exe running the batch file).
    """
    import ctypes
    from ctypes import wintypes

    class PROCESSENTRY32W(ctypes.Structure):
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD),
                    ("th32ProcessID", wintypes.DWORD), ("th32DefaultHeapID", ctypes.c_size_t),
                    ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
                    ("th32ParentProcessID", wintypes.DWORD), ("pcPriClassBase", ctypes.c_long),
                    ("dwFlags", wintypes.DWORD), ("szExeFile", ctypes.c_wchar * 260)]

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    k32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    k32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
    k32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
    k32.CloseHandle.argtypes = [wintypes.HANDLE]

    parents: dict[int, int] = {}
    snap = k32.CreateToolhelp32Snapshot(0x2, 0)          # TH32CS_SNAPPROCESS
    if not snap or snap == wintypes.HANDLE(-1).value:
        return []
    try:
        entry = PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
        ok = k32.Process32FirstW(snap, ctypes.byref(entry))
        while ok:
            parents[entry.th32ProcessID] = entry.th32ParentProcessID
            ok = k32.Process32NextW(snap, ctypes.byref(entry))
    finally:
        k32.CloseHandle(snap)

    chain, pid = [], os.getpid()
    while len(chain) < limit:
        pid = parents.get(pid, 0)
        if not pid or pid in chain:
            break
        chain.append(pid)
    return chain


def borrow_caller_console() -> bool:
    """Write to the console of whoever started us, if there is one.

    Returns True when stdout/stderr now reach a console. Never raises: a
    scheduled task has no console anywhere up the chain, and that is fine.
    """
    if has_console():
        _forgive_missing_characters()
        return True
    if sys.platform != "win32":
        _to_null()
        return False
    try:
        import ctypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.AttachConsole.argtypes = [ctypes.c_uint32]
        attached = bool(k32.AttachConsole(0xFFFFFFFF))   # ATTACH_PARENT_PROCESS
        if not attached:
            for pid in _ancestor_pids():
                if k32.AttachConsole(pid):
                    attached = True
                    break
        if attached:
            # "CONOUT$" opens as a real console stream (UTF-16 under the
            # hood), so Korean prints correctly whatever the code page.
            sys.stdout = open("CONOUT$", "w", encoding="utf-8", errors="replace", buffering=1)
            sys.stderr = open("CONOUT$", "w", encoding="utf-8", errors="replace", buffering=1)
            try:
                sys.stdin = open("CONIN$", "r", encoding="utf-8", errors="replace")
            except OSError:
                pass
            return True
    except Exception:
        pass
    _to_null()
    return False


def send_to_log(log_dir: Path) -> Path | None:
    """For the tray app: anything printed lands in <log_dir>/console.log."""
    if has_console():
        _forgive_missing_characters()
        return None
    try:
        log_dir.mkdir(parents=True, exist_ok=True)
        path = log_dir / "console.log"
        # Keep the file from growing without bound across months of use.
        if path.exists() and path.stat().st_size > 2_000_000:
            path.replace(log_dir / "console.old.log")
        stream = open(path, "a", encoding="utf-8", errors="replace", buffering=1)
        sys.stdout = sys.stderr = stream
        return path
    except OSError:
        _to_null()
        return None


def _forgive_missing_characters() -> None:
    """Sent to a file or a pipe, output is in the PC's own code page, where a
    character it lacks ("—" in cp949) would end the program."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")


def _to_null() -> None:
    null = open(os.devnull, "w", encoding="utf-8")
    if sys.stdout is None:
        sys.stdout = null
    if sys.stderr is None:
        sys.stderr = null


def message_box(text: str, title: str = "더벨 News Clipper", *, error: bool = True,
                ask: bool = False) -> bool:
    """A Windows message box — the only way to tell someone something when
    there is no console. With ask=True it is a Yes/No question and returns
    True for Yes. Elsewhere it prints instead (and answers Yes)."""
    if sys.platform != "win32":
        print(f"[{title}] {text}")
        return True
    try:
        import ctypes
        flags = 0x00040000 | 0x00010000            # MB_TOPMOST | MB_SETFOREGROUND
        flags |= 0x10 if error else 0x40            # MB_ICONERROR / MB_ICONINFORMATION
        if ask:
            flags = (flags & ~0x10 & ~0x40) | 0x30 | 0x4   # MB_ICONWARNING | MB_YESNO
        res = ctypes.windll.user32.MessageBoxW(None, text, title, flags)
        return res == 6 if ask else True           # IDYES
    except Exception:
        return True
