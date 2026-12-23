"""Uninstalling: what this copy put outside its own folder.

The uninstaller (installer/clipper.iss) removes the program files, and the
settings beside them if asked to. Only the app can tell which daily tasks and
which start-with-Windows entry are its own and not another copy's.
"""
from __future__ import annotations

import os
from pathlib import Path


def leave(purge: bool = False) -> None:
    """Take the tasks and the start with Windows away; with `purge` the saved
    keys and passwords too. The switches in state/ stay as they are: a copy
    installed here again picks the daily run up from them."""
    from app.auto import schedule
    from app.config import SECRET_FIELDS
    from app.utils import autostart, procs, secrets

    mine = schedule.this_copy()
    if _same(schedule._registered_target(), mine):
        schedule.unregister()
    if _same(procs.target_of(autostart.registered() or ""), mine):
        autostart.set_enabled(False)
    if purge:
        for name in SECRET_FIELDS:
            secrets.delete(name)


def _same(a: Path | None, b: Path | None) -> bool:
    if a is None or b is None:
        return False
    try:
        return os.path.samefile(a, b)
    except OSError:                     # one of them is gone
        return os.path.normcase(a) == os.path.normcase(b)
