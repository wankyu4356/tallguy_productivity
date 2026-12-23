"""Start the clipper in the system tray when the user signs in to Windows.

One value under HKCU\\...\\Run — per user, no admin rights, and what Windows'
own "시작 앱" settings page lists and can switch off. The entry starts the app
with --background: tray icon only, no browser window.
"""
from __future__ import annotations

import sys

from app.utils import procs

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
# Where Windows notes entries the user switched off in Task Manager or 시작 앱:
# 12 bytes, the first one odd when off.
APPROVED_KEY = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"
VALUE_NAME = "TheBellNewsClipper"


def available() -> bool:
    return sys.platform == "win32"


def command() -> str:
    """The command line Windows runs at sign-in."""
    return procs.quoted(procs.self_command("--background"))


def registered() -> str:
    """The command line in the registry now, "" when there is none."""
    if not available():
        return ""
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            return str(winreg.QueryValueEx(key, VALUE_NAME)[0] or "")
    except OSError:
        return ""


def _switched_off_in_windows() -> bool:
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, APPROVED_KEY) as key:
            value, _ = winreg.QueryValueEx(key, VALUE_NAME)
        return bool(value) and bool(bytes(value)[0] & 1)
    except (OSError, TypeError, IndexError):
        return False


def is_enabled() -> bool:
    """Whether Windows will really start the app at sign-in."""
    return bool(registered()) and not _switched_off_in_windows()


def set_enabled(on: bool) -> bool:
    """Add or remove the entry. True when Windows now does as asked."""
    if not available():
        return False
    import winreg
    try:
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, 0,
                                winreg.KEY_SET_VALUE) as key:
            if on:
                winreg.SetValueEx(key, VALUE_NAME, 0, winreg.REG_SZ, command())
            else:
                _delete(key)
        # The switch in Windows' own settings would otherwise outlast this one.
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, APPROVED_KEY, 0,
                            winreg.KEY_SET_VALUE) as key:
            _delete(key)
    except FileNotFoundError:
        pass                        # nothing was ever switched off here
    except OSError:
        return False
    return is_enabled() == on


def _delete(key) -> None:
    import winreg
    try:
        winreg.DeleteValue(key, VALUE_NAME)
    except FileNotFoundError:
        pass


def refresh() -> None:
    """Point an entry whose program is gone (moved, reinstalled elsewhere) at
    this copy. An entry for another copy that still exists is left alone."""
    now = registered()
    if now and now != command():
        target = procs.target_of(now)
        if target is None or not target.exists() or target == procs.target_of(command()):
            set_enabled(True)
