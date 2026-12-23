"""Newer versions: finding one, fetching it, handing over to its installer.

A release is one file on the project's GitHub page, an installer named
NewsClipping_Setup_<version>.exe. Updating runs it over this copy: it
waits for the app to close, swaps the program files, leaves the settings and
records beside them alone, and starts the app again (installer/clipper.iss).
Should that fail it puts the old files back and starts those.

Nothing about this PC is sent: the app asks for the public list of releases.

Standard library only, and none of the app's settings: `--update` has to work
when a broken version can't even start.

state/update/   update.json    when it last looked, what it found, how the
                               last update went
                running.json   an update under way
                *.exe          the installer, until it has done its work
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import ssl
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from app.utils import procs
from app.utils.paths import app_dir, data_path, is_frozen
from app.version import VERSION

REPO = "wankyu4356/tallguy_productivity"
PAGE = f"https://github.com/{REPO}/releases"
_API = f"https://api.github.com/repos/{REPO}/releases?per_page=20"
_FILES = f"https://github.com/{REPO}/releases/download/"

INSTALLER = re.compile(r"NewsClipping_Setup_(\d+\.\d+\.\d+)\.exe")
_HEADERS = {"User-Agent": "app-updater", "Accept": "application/vnd.github+json"}
CHECK_TIMEOUT = 15
DOWNLOAD_TIMEOUT = 60           # without a single byte, not for the whole file
_CHUNK = 1 << 18
MAX_INSTALLER_BYTES = 1_000_000_000


class UpdateError(Exception):
    """Why it did not work, in words for the person at the screen."""


# --- versions ------------------------------------------------------------------
def number(version: str) -> tuple[int, ...]:
    """"1.10.2" → (1, 10, 2); () for anything else."""
    return tuple(map(int, version.split("."))) if re.fullmatch(r"\d+(\.\d+)*", version or "") else ()


def kind() -> str:
    """How this copy got here: installed | portable (a loose exe) | source."""
    if not is_frozen():
        return "source"
    return "installed" if any(app_dir().glob("unins*.exe")) else "portable"


# --- what is remembered -----------------------------------------------------------
_lock = threading.RLock()


def folder() -> Path:
    return data_path("state", "update")


def _read(name: str) -> dict:
    try:
        data = json.loads((folder() / name).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(name: str, data: dict) -> None:
    folder().mkdir(parents=True, exist_ok=True)
    tmp = folder() / f"{name}.tmp"
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    _replace(tmp, folder() / name)


def _save(**changes) -> None:
    with _lock:
        _write("update.json", {**_read("update.json"), **changes})


def _replace(tmp: Path, target: Path) -> None:
    """Path.replace, patient with a virus scanner that has one of them open."""
    for wait in (0.1, 0.3, 1, 3, None):
        try:
            tmp.replace(target)
            return
        except PermissionError:
            if wait is None:
                raise
            time.sleep(wait)


# --- looking ------------------------------------------------------------------------
def _source() -> tuple[str, str]:
    """(the list of releases, what every download address has to start with).
    The variable points a test at a server on this PC, and nowhere else."""
    test = os.environ.get("CLIPPER_UPDATE_SOURCE", "")
    if re.match(r"http://127\.0\.0\.1:\d+/", test):
        return test, test.rpartition("/")[0] + "/"
    return _API, _FILES


def _open(url: str, timeout: float):
    return urllib.request.urlopen(urllib.request.Request(url, headers=_HEADERS), timeout=timeout)


def newest(releases: list) -> dict | None:
    """The published release with the highest version, or None. By version, not
    by date: a fix to an old version may well come out later."""
    best: dict | None = None
    for r in releases if isinstance(releases, list) else []:
        if r.get("draft") or r.get("prerelease"):
            continue
        for asset in r.get("assets") or []:
            m = INSTALLER.fullmatch(asset.get("name") or "")
            digest = re.fullmatch(r"sha256:([0-9a-f]{64})", asset.get("digest") or "")
            url, size = asset.get("browser_download_url") or "", asset.get("size") or 0
            if not (m and digest and url.startswith(_source()[1]) and 0 < size < MAX_INSTALLER_BYTES
                    and asset.get("state", "uploaded") == "uploaded"):
                continue
            if best is None or number(m.group(1)) > number(best["version"]):
                best = {"version": m.group(1), "file": m.group(0), "url": url, "size": size,
                        "sha256": digest.group(1), "notes": _notes(r.get("body") or ""),
                        "published": (r.get("published_at") or "")[:10]}
    return best


def _notes(body: str) -> list[str]:
    """What changed: the release text's bullet points, as plain lines."""
    lines = [m.group(1).strip() for m in re.finditer(r"^\s*[-*]\s+(.+)$", body, re.M)]
    return [re.sub(r"[*_`]{1,3}", "", ln)[:200] for ln in lines][:12]


def _why(e: Exception) -> str:
    if isinstance(e, UpdateError):
        return str(e)
    if isinstance(e, urllib.error.HTTPError):
        if e.code in (403, 429):
            return "GitHub이 잠시 요청을 막고 있어요. 한 시간쯤 뒤에 다시 확인해 주세요."
        return f"업데이트 서버가 이상한 답을 했어요 ({e.code})."
    reason = getattr(e, "reason", e)
    if isinstance(reason, ssl.SSLError):
        return "업데이트 서버와 안전하게 연결하지 못했어요. 회사 보안 장비가 막고 있을 수 있어요."
    if isinstance(e, (urllib.error.URLError, TimeoutError, ConnectionError)):
        return "업데이트 서버(github.com)에 연결하지 못했어요. 인터넷 연결을 확인해 주세요."
    if isinstance(e, OSError):
        return f"파일을 저장하지 못했어요 ({e.strerror or type(e).__name__})."
    return f"업데이트를 확인하지 못했어요 ({type(e).__name__})."


def check() -> dict:
    """Look for a newer version now and remember the answer. Returns status()."""
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    try:
        with _open(_source()[0], CHECK_TIMEOUT) as r:
            latest = newest(json.loads(r.read(8_000_000)))
        _save(checked_at=now, error="", latest=latest)
    except Exception as e:
        _save(checked_at=now, error=_why(e))
    return status()


def status() -> dict:
    """What the pages and the tray show. Reads one small file."""
    known = _read("update.json")
    latest = known.get("latest") or None
    return {"version": VERSION, "kind": kind(), "page": PAGE,
            "latest": latest,
            "available": bool(latest) and number(latest["version"]) > number(VERSION),
            "checked_at": known.get("checked_at", ""), "error": known.get("error", ""),
            "job": dict(_job) or None, "last": known.get("last")}


def hours_since_check() -> float:
    try:
        then = datetime.fromisoformat(_read("update.json")["checked_at"])
        return max(0.0, (datetime.now(timezone.utc) - then).total_seconds() / 3600)
    except (KeyError, TypeError, ValueError):
        return 1e9


def first_word(version: str) -> bool:
    """True once per version: whether to bring it up unasked."""
    if _read("update.json").get("told") == version:
        return False
    _save(told=version)
    return True


# --- fetching --------------------------------------------------------------------------
def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        while block := f.read(_CHUNK):
            digest.update(block)
    return digest.hexdigest()


def fetch(latest: dict, on_progress: Callable[[int], None] = lambda percent: None) -> Path:
    """Download the installer, make sure it is the published one, and return
    where it is. Raises UpdateError."""
    target = folder() / latest["file"]
    try:
        if target.is_file() and _sha256(target) == latest["sha256"]:
            return target
        folder().mkdir(parents=True, exist_ok=True)
        _sweep()
        part = target.with_suffix(".part")
        digest, got = hashlib.sha256(), 0
        with _open(latest["url"], DOWNLOAD_TIMEOUT) as r, open(part, "wb") as f:
            while block := r.read(_CHUNK):
                got += len(block)
                if got > latest["size"]:
                    break
                digest.update(block)
                f.write(block)
                on_progress(got * 100 // latest["size"])
        if got != latest["size"] or digest.hexdigest() != latest["sha256"]:
            part.unlink(missing_ok=True)
            raise UpdateError("내려받은 파일이 배포된 파일과 달라서 쓰지 않았어요. 잠시 뒤 다시 해 주세요.")
        _replace(part, target)
        return target
    except Exception as e:
        raise UpdateError(_why(e)) from e


def tidy() -> None:
    """Later, when the installer that started this copy has closed as well."""
    if not _job and not (folder() / "running.json").exists():
        _sweep()


def _sweep() -> None:
    """Remove earlier installers and unfinished downloads, under any name: 1.0.0
    and 1.0.1 fetch the file by another."""
    for path in folder().glob("*_Setup_*"):
        try:
            path.unlink()
        except OSError:
            pass


# --- installing ----------------------------------------------------------------------------
def hand_over(setup: Path, latest: dict, port: int | None = None, show: bool = False) -> bool:
    """Start the installer. An installed copy is replaced without questions,
    and True says that the app has to close now for it. A loose exe gets the
    full installer, which asks where to go and closes the app itself. `port`:
    where the open pages expect the app again. `show`: open one afterwards."""
    if kind() != "installed":
        procs.start([str(setup), f"/OLDCOPY={app_dir()}"], cwd=folder())
        return False
    log = data_path("logs", f"update_{latest['version']}.log")
    log.parent.mkdir(parents=True, exist_ok=True)
    _write("running.json", {"from": VERSION, "to": latest["version"], "port": port, "show": show,
                            "log": str(log), "at": time.time()})
    try:
        procs.start([str(setup), "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/UPDATE=1",
                     f"/DIR={app_dir()}", f"/LOG={log}"], cwd=folder())
    except OSError:
        (folder() / "running.json").unlink(missing_ok=True)
        raise
    return True


def finish() -> dict | None:
    """At every start: was there an update under way, and did it work? Returns
    {ok, from, to, port, show, log}, or None."""
    run = _read("running.json")
    if not run:
        return None
    (folder() / "running.json").unlink(missing_ok=True)
    result = {k: run.get(k) for k in ("from", "to", "port", "show", "log")}
    result["ok"] = number(VERSION) >= number(run.get("to") or "")
    _save(last={**result, "at": datetime.now(timezone.utc).isoformat(timespec="seconds")})
    if result["ok"]:
        _sweep()
    return result


_job: dict = {}         # the update this app is fetching: {stage, percent, error, version}


def start(latest: dict, port: int, close: Callable[[], None], busy: Callable[[], str] = lambda: "") -> bool:
    """Fetch and install in the background, then `close` the app. False when
    that is already going on. `busy` says whether closing would cut something
    off: a clipping may have begun during the download."""
    with _lock:
        if _job.get("stage") in ("download", "install"):
            return False
        _job.clear()
        _job.update(stage="download", percent=0, error="", version=latest["version"])

    def run() -> None:
        try:
            setup = fetch(latest, lambda percent: _job.update(percent=percent))
            if busy():
                raise UpdateError("다 받았는데 그 사이에 클리핑이 시작됐어요. 끝난 다음에 다시 눌러 주시면 "
                                  "바로 설치할게요.")
            _job.update(stage="install", percent=100)
            if hand_over(setup, latest, port):
                close()
            else:
                _job.update(stage="handed")
        except Exception as e:
            _job.update(stage="error", error=_why(e))

    threading.Thread(target=run, name="update", daemon=True).start()
    return True
