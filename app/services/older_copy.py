"""A copy of the app that was used here before, and what to take from it.

The installed app has a folder of its own. Whatever was used until then (an
executable in dist\\, the source folder) kept everything beside itself: the
thebell ID, the watchlist, what was already delivered, the signed-in browser.
This finds such a copy and takes its things over, so nobody fills in the
settings twice. It copies; the old folder stays as it was, except that its
daily run is switched off once this copy has taken that over.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
from datetime import datetime
from pathlib import Path

from app.config import settings
from app.utils import autostart, procs
from app.utils.logging import get_logger
from app.utils.paths import app_dir, data_path

logger = get_logger(__name__)

EXE = "TheBellNewsClipper.exe"
PROFILES = ("browser_profile", "browser_profile_auto")
# About the copy that wrote them, not about the work.
_ITS_OWN = {"instance.json", "instance.lock", "auto.lock", "progress.json", "probe.json", "schedule.json",
            "daily.json", "last_trial.json", "older_copy.txt"}
# What Edge fills again by itself: most of a profile's size, none of its value.
_CACHES = {"cache", "code cache", "gpucache", "grshadercache", "graphitedawncache", "dawncache",
           "dawngraphitecache", "dawnwebgpucache", "shadercache", "cachestorage", "scriptcache", "crashpad",
           "browsermetrics", "component_crx_cache", "extensions_crx_cache", "safe browsing", "lockfile",
           "singletonlock", "singletoncookie", "singletonsocket", "devtoolsactiveport"}
_PATHS = {"OUTPUT_DIR", "BROWSER_PROFILE_DIR", "LOG_DIR", "AUTO_PROFILE_DIR", "ARCHIVE_DIR", "STATE_DIR"}


# --- finding it ----------------------------------------------------------------
def _hint() -> Path | None:
    """The copy that was running, or that asked for this installer
    (installer/clipper.iss writes it down)."""
    try:
        text = data_path("state", "older_copy.txt").read_text(encoding="utf-8-sig").strip()
        return Path(text) if text else None
    except (OSError, ValueError):
        return None


def _places() -> list[Path]:
    """Folders worth a look, likeliest first."""
    from app.auto import schedule
    known = [_hint(), procs.target_of(autostart.registered() or "")]
    if schedule.available():
        known.append(schedule._registered_target())
    out = [p if p.is_dir() else p.parent for p in known if p]
    home = Path.home()
    for place in (home, home / "Desktop", home / "Documents", home / "Downloads",
                  *(Path(os.environ[v]) / "Desktop" for v in ("OneDrive", "OneDriveCommercial") if os.environ.get(v))):
        try:
            out += [p for p in place.iterdir() if p.is_dir() and not p.name.startswith(".")
                    and any((p / name).is_file() for name in (EXE, "launcher.py", f"dist/{EXE}"))]
        except OSError:
            continue
    # An executable in dist\ belongs to a source folder, and the other way round.
    return [q for p in out for q in ((p, p.parent) if p.name.lower() == "dist" else (p, p / "dist"))]


def find() -> list[dict]:
    """Copies with something to take over, the last used first."""
    seen, found = {_same(app_dir())}, []
    for folder in _places():
        if _same(folder) in seen:
            continue
        seen.add(_same(folder))
        about = describe(folder)
        if about:
            found.append(about)
    return sorted(found, key=lambda d: d["used"], reverse=True)


def _same(folder: Path) -> str:
    try:
        return os.path.normcase(str(folder.resolve()))
    except OSError:
        return os.path.normcase(str(folder))


def look(folder: Path) -> dict | None:
    """The same for a folder someone picked, or the one just below or above."""
    for place in (folder, folder / "dist", folder.parent):
        if _same(place) != _same(app_dir()) and (about := describe(place)):
            return about
    return None


def describe(folder: Path) -> dict | None:
    """{path, used, holds} for a folder that has this app's things in it."""
    try:
        env, state = folder / ".env", folder / "state"
        records = [p for p in state.glob("*.json") if p.name not in _ITS_OWN] if state.is_dir() else []
        named = any((folder / name).is_file() for name in (EXE, "launcher.py"))
        ours = env.is_file() and ("THEBELL_ID" in read_env(folder) or named)
        if not (ours or (records and named)):
            return None
        holds = ["설정"] if ours else []
        names = {p.name for p in records}
        if "watchlist.json" in names:
            holds.append("관심 목록")
        if names & {"state.json", "ledger.json"}:
            holds.append("전달 기록")
        if any((folder / "eval").glob("*.json")):
            holds.append("고친 사례")
        if any((folder / p).is_dir() for p in PROFILES):
            holds.append("로그인 상태")
        used = max(p.stat().st_mtime for p in ([env] if ours else []) + records)
    except (OSError, ValueError):
        return None
    return {"path": str(folder), "used": datetime.fromtimestamp(used).strftime("%Y-%m-%d"), "holds": holds}


def read_env(folder: Path) -> dict[str, str]:
    """Its .env, without the places that are inside its own folder."""
    values: dict[str, str] = {}
    for raw in (folder / ".env").read_text(encoding="utf-8-sig", errors="replace").splitlines():
        key, sep, value = raw.strip().partition("=")
        if sep and not key.startswith("#"):
            values[key.strip()] = value.strip().strip('"').strip("'")
    return {k: v for k, v in values.items() if k not in _PATHS or (v and _outside(v, folder))}


def _outside(value: str, folder: Path) -> bool:
    path = Path(value)
    return path.is_absolute() and not _same(path).startswith(_same(folder))


# --- taking it over ---------------------------------------------------------------
def bring_records(folder: Path) -> dict:
    """Copy everything but the settings. What this copy already has stays as
    it is. Returns {brought, left} in words."""
    brought, left = [], []

    def files(source: Path, target: Path, pattern: str = "*.json", skip: set[str] = frozenset()) -> int:
        n = 0
        for path in source.glob(pattern) if source.is_dir() else []:
            if path.is_file() and path.name not in skip and not (target / path.name).exists():
                target.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, target / path.name)
                n += 1
        return n

    state_dir = Path(settings.STATE_DIR)
    had_list = (state_dir / "watchlist.json").exists()
    if files(folder / "state", state_dir, skip=_ITS_OWN):
        brought.append("전달 기록")
        if not had_list and (state_dir / "watchlist.json").exists():
            brought.append("관심 목록")
    if files(folder / "eval", data_path("eval")):
        brought.append("고친 사례")
    for name, target in zip(PROFILES, (settings.BROWSER_PROFILE_DIR, settings.AUTO_PROFILE_DIR)):
        done = _bring_profile(folder / name, Path(target))
        if done is not None and "로그인 상태" not in brought + left:
            (brought if done else left).append("로그인 상태")
    fonts = data_path("fonts")
    if files(folder / "fonts", fonts, "*.ttf") + files(folder / "app" / "static" / "fonts" / "brand", fonts, "*.ttf"):
        brought.append("보고서 글꼴")
    return {"brought": brought, "left": left}


def _bring_profile(source: Path, target: Path) -> bool | None:
    """None when there was nothing to do. An Edge that still has the old
    profile open keeps its files to itself: then none of it is taken, half a
    profile being worse than a fresh one."""
    if not source.is_dir() or (target.is_dir() and any(target.iterdir())):
        return None
    part = target.with_name(target.name + ".part")
    shutil.rmtree(part, ignore_errors=True)
    try:
        shutil.copytree(source, part, ignore=lambda _, names: [n for n in names if n.lower() in _CACHES])
        if target.is_dir():
            target.rmdir()
        part.rename(target)
        return True
    except (OSError, shutil.Error) as e:
        logger.warning(f"[가져오기] 브라우저 프로필을 복사하지 못함: {type(e).__name__}")
        shutil.rmtree(part, ignore_errors=True)
        return False


def take_over(folder: Path) -> list[str]:
    """Start with Windows and run daily in place of the old copy, if it did."""
    from app.auto import schedule
    out = []

    def its(target: Path | None) -> bool:
        return bool(target) and _same(target.parent) == _same(folder)

    switch = folder / "state" / "schedule.json"
    try:
        was = json.loads(switch.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        was = {}
    was = was if isinstance(was, dict) else {}
    if schedule.available() and not schedule.enabled():
        if was.get("enabled") or ("enabled" not in was and its(schedule._registered_target())):
            schedule.turn_on()
            out.append("매일 자동 클리핑")
            try:                    # or both would do it, each on its own clock
                switch.parent.mkdir(exist_ok=True)
                switch.write_text(json.dumps({**was, "enabled": False}, ensure_ascii=False), encoding="utf-8")
            except OSError as e:
                logger.warning(f"[가져오기] 예전 폴더의 자동 실행을 끄지 못함: {e}")
    if sys.platform == "win32" and its(procs.target_of(autostart.registered() or "")):
        if autostart.set_enabled(True):
            out.append("Windows 시작할 때 같이 켜기")
    return out
