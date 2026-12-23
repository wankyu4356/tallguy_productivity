"""What Clawd has to remember on this PC (state/clawd.json): whether he may
come out, how big he is, whether he should be quiet, what he wears.

The tray, the settings page and he himself all write here, each only what it
changes.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

DEFAULTS = {
    "desktop": True,            # comes out on the desktop while there is work
    "size": "m",                # s, m, l
    "quiet": False,             # no chatter, only what matters
    "hat": None, "wear": None,
    "met": False,               # has introduced himself
    "last_exit": "", "last_enter": "",
    "pokes": 0,                 # how often he has been clicked, ever
    "sent_home": "",            # the job he was told to stay away from
    "secrets": [],              # what has been found out about him on the pages
}


def folder() -> Path:
    try:
        from app.config import settings
        return Path(settings.STATE_DIR)
    except Exception:           # settings that can't be read are not his problem
        from app.utils.paths import data_path
        return data_path("state")


def _file() -> Path:
    return folder() / "clawd.json"


def load() -> dict:
    try:
        data = json.loads(_file().read_text(encoding="utf-8"))
        known = {k: v for k, v in data.items() if k in DEFAULTS} if isinstance(data, dict) else {}
    except (OSError, ValueError):
        known = {}
    prefs = {**DEFAULTS, **known}
    if prefs["size"] not in ("s", "m", "l"):
        prefs["size"] = "m"
    found = prefs["secrets"] if isinstance(prefs["secrets"], list) else []
    prefs["secrets"] = [s for s in found if isinstance(s, str) and s.isalpha() and s.isascii()][:60]
    return prefs


def save(**changes) -> dict:
    prefs = {**load(), **{k: v for k, v in changes.items() if k in DEFAULTS}}
    path = _file()
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(json.dumps(prefs, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, path)
    except OSError:             # read by someone this instant: not worth a wait
        tmp.unlink(missing_ok=True)
    return prefs
