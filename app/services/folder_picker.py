"""The Windows "choose a folder" window, for paths picked on the settings page.

The page runs in a browser, which cannot hand a server a folder path, so the
server opens the dialog itself. It runs in a child PowerShell process rather
than through ctypes in this one: a fault in a native dialog then ends that
process, not the tray app.

The script is a fixed string with no double quotes or backslashes, so it
survives Windows command-line quoting unchanged. The title and the starting
folder go in through environment variables, so nothing the page sends ever
becomes code. The chosen path comes back as base64 UTF-8, so a Korean folder
name survives whatever code page the console is using.
"""
from __future__ import annotations

import base64
import os
import re
import subprocess
import sys
import threading
from dataclasses import dataclass
from pathlib import Path

from app.utils.logging import get_logger

logger = get_logger(__name__)

# Long enough to browse a slow network share; the dialog closes after this.
TIMEOUT_SECONDS = 600
CREATE_NO_WINDOW = 0x08000000

# A hidden owner window that is TopMost puts the dialog above the browser that
# asked for it (a background process may not take the foreground itself).
SCRIPT = "; ".join([
    "$ErrorActionPreference='Stop'",
    "Add-Type -AssemblyName System.Windows.Forms",
    "[System.Windows.Forms.Application]::EnableVisualStyles()",
    "$owner=New-Object System.Windows.Forms.Form -Property @{TopMost=$true;ShowInTaskbar=$false}",
    "$d=New-Object System.Windows.Forms.FolderBrowserDialog",
    "$d.Description=[string]$env:CLIPPER_PICK_TITLE",
    "$d.ShowNewFolderButton=$true",
    "$start=[string]$env:CLIPPER_PICK_START",
    "if($start -and [System.IO.Directory]::Exists($start)){$d.SelectedPath=$start}",
    "$r=$d.ShowDialog($owner)",
    "$owner.Dispose()",
    "if($r -eq [System.Windows.Forms.DialogResult]::OK -and $d.SelectedPath)"
    "{[Console]::Out.Write('OK:'+[Convert]::ToBase64String("
    "[System.Text.Encoding]::UTF8.GetBytes($d.SelectedPath)))}"
    "else{[Console]::Out.Write('CANCEL')}",
])

_OK_RE = re.compile(r"OK:([A-Za-z0-9+/=]+)")
_lock = threading.Lock()


@dataclass(frozen=True)
class Picked:
    status: str            # picked | cancelled | busy | unsupported | failed
    path: str = ""
    message: str = ""


def supported() -> bool:
    return sys.platform == "win32"


def _powershell() -> str:
    root = os.environ.get("SystemRoot") or r"C:\Windows"
    exe = Path(root) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    return str(exe) if exe.exists() else "powershell.exe"


def _run(title: str, start: str) -> subprocess.CompletedProcess:
    env = dict(os.environ, CLIPPER_PICK_TITLE=title, CLIPPER_PICK_START=start)
    return subprocess.run(
        [_powershell(), "-NoProfile", "-NonInteractive", "-STA", "-Command", SCRIPT],
        capture_output=True, timeout=TIMEOUT_SECONDS, env=env,
        stdin=subprocess.DEVNULL, creationflags=CREATE_NO_WINDOW if supported() else 0,
    )


def read_output(stdout: bytes) -> str | None:
    """The chosen folder from the script's output, '' for cancel, None if unreadable."""
    text = stdout.decode("ascii", "replace")
    m = _OK_RE.search(text)
    if m:
        try:
            return base64.b64decode(m.group(1), validate=True).decode("utf-8").strip()
        except (ValueError, UnicodeDecodeError):
            return None
    return "" if "CANCEL" in text else None


def pick(title: str, start: str = "") -> Picked:
    """Show the dialog and wait for it. One at a time: a second click while the
    window is open says so instead of stacking another window behind it."""
    if not supported():
        return Picked("unsupported", message="폴더 선택 창은 Windows에서만 열려요. 경로를 직접 입력해 주세요.")
    if not _lock.acquire(blocking=False):
        return Picked("busy", message="폴더 선택 창이 이미 열려 있어요. 작업 표시줄에서 찾아 주세요.")
    try:
        proc = _run(title, start)
    except subprocess.TimeoutExpired:
        return Picked("cancelled", message="오래 고르지 않아 창을 닫았어요.")
    except OSError as e:
        logger.warning(f"[폴더 선택] 창을 열지 못함 | {e}")
        return Picked("failed", message="폴더 선택 창을 열지 못했어요. 경로를 직접 입력해 주세요.")
    finally:
        _lock.release()
    path = read_output(proc.stdout or b"")
    if path is None:
        err = (proc.stderr or b"").decode("utf-8", "replace").strip().splitlines()
        logger.warning(f"[폴더 선택] 결과를 읽지 못함 (exit {proc.returncode}) | {' / '.join(err[-3:])[:300]}")
        return Picked("failed", message="폴더 선택 창을 열지 못했어요. 경로를 직접 입력해 주세요.")
    if not path:
        return Picked("cancelled")
    return Picked("picked", path=path)
