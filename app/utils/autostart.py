"""Start the clipper in the system tray when the user signs in to Windows.

One value under HKCU\\...\\Run — per user, no admin rights, and what Windows'
own "시작 앱" settings page lists and can switch off. The entry starts the app
with --background: tray icon only, no browser window.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

from app.utils.paths import app_dir, is_frozen

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE_NAME = "TheBellNewsClipper"


def available() -> bool:
    return sys.platform == "win32"


def command() -> str:
    """The command line Windows runs at sign-in."""
    if is_frozen():
        return f'"{os.path.abspath(sys.executable)}" --background'
    # From source: pythonw has no console window to leave behind.
    exe = Path(sys.executable)
    windowless = exe.with_name("pythonw.exe")
    runner = windowless if windowless.exists() else exe
    return f'"{runner}" "{app_dir() / "launcher.py"}" --background'


def is_enabled() -> bool:
    if not available():
        return False
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            value, _ = winreg.QueryValueEx(key, VALUE_NAME)
        return bool(value)
    except OSError:
        return False


def set_enabled(on: bool) -> bool:
    """Add or remove the entry. True when the registry now matches `on`."""
    if not available():
        return False
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0,
                            winreg.KEY_SET_VALUE) as key:
            if on:
                winreg.SetValueEx(key, VALUE_NAME, 0, winreg.REG_SZ, command())
            else:
                try:
                    winreg.DeleteValue(key, VALUE_NAME)
                except FileNotFoundError:
                    pass
    except OSError:
        return False
    return is_enabled() == on
