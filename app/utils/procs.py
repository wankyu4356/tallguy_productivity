"""Starting this app again, or another program, so that it lives on its own.

Packaged with PyInstaller, a program passes two things on to whatever it
starts: the folder Windows searches for DLLs (its own unpacked one) and, for
another copy of itself, "use the files I already unpacked". A copy that
outlives this one, or an installer that replaces it, must inherit neither.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path

from app.utils.paths import app_dir, is_frozen

# Set by launcher.py for this process only; a new copy decides for itself.
_OURS = ("CLIPPER_OPEN_BROWSER", "PORT")


def self_command(*flags: str) -> list[str]:
    """How to start this app: the executable, or Python on launcher.py."""
    if is_frozen():
        return [os.path.abspath(sys.executable), *flags]
    # pythonw has no console window to flash up or leave behind.
    exe = Path(sys.executable)
    windowless = exe.with_name("pythonw.exe")
    return [str(windowless if windowless.exists() else exe),
            str(app_dir() / "launcher.py"), *flags]


def quoted(command: list[str]) -> str:
    """The command as one line for the registry: every path in quotes."""
    return " ".join(a if a.startswith("--") else f'"{a}"' for a in command)


def target_of(line: str) -> Path | None:
    """The copy of the app a registered command line starts: its executable,
    or its launcher.py when it runs from source."""
    paths = re.findall(r'"([^"]+)"', line)
    if not paths:
        first = line.strip().split(" --")[0].strip()
        paths = [first] if first else []
    return Path(paths[-1]) if paths else None


@contextmanager
def _plain_dll_search():
    """Without the bundle's folder on the DLL search path, which a started
    program would inherit."""
    if sys.platform != "win32" or not is_frozen():
        yield
        return
    import ctypes
    k32 = ctypes.windll.kernel32
    k32.SetDllDirectoryW(None)
    try:
        yield
    finally:
        k32.SetDllDirectoryW(ctypes.c_wchar_p(getattr(sys, "_MEIPASS", None)))


def start(command: list[str], cwd: Path | None = None, **env: str) -> subprocess.Popen:
    """Start a program that keeps running after this one ends. No window of
    ours, no shared streams. Raises OSError when it cannot be started."""
    environ = {k: v for k, v in os.environ.items() if k not in _OURS}
    if is_frozen():
        environ["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    environ.update(env)
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    with _plain_dll_search():
        return subprocess.Popen(command, cwd=str(cwd or app_dir()), env=environ, close_fds=True,
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, creationflags=flags,
                                start_new_session=sys.platform != "win32")
