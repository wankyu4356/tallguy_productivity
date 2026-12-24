"""The desktop Clawd as a program: TheBellNewsClipper.exe --clawd.

The app starts it (companion.py) when a clipping begins or when he is called.
It ends when he has gone.
"""
from __future__ import annotations

import sys

from app.utils.logging import get_logger, setup_logging

logger = get_logger(__name__)


def main() -> int:
    if sys.platform != "win32":
        print("바탕화면의 Clawd는 Windows에서만 나와요.")
        return 0
    from app.clawd import companion, prefs
    place = companion.take_place()
    if place is None:                       # he is out already, and reads the same news
        return 0
    _log()
    from app.clawd import window
    window.real_pixels()
    try:
        window.Stage(prefs.load(), lambda **changes: prefs.save(**changes), companion.Errand, _open_app).run()
    except Exception as e:
        logger.warning(f"[Clawd] 바탕화면에 나오지 못함 | {type(e).__name__}: {e}", exc_info=True)
        return 1
    return 0


def _log() -> None:
    """Only what goes wrong is worth writing down."""
    try:
        from app.config import settings
        setup_logging("WARNING", log_dir=settings.LOG_DIR, keep_days=settings.LOG_KEEP_DAYS, name="clawd")
    except Exception:
        pass


def _open_app(_: str) -> None:
    """No page to open: the app itself, which opens its own."""
    from app.utils import instance, procs
    url = instance.running_url()
    if url:
        import webbrowser
        webbrowser.open(url)
    else:
        procs.start(procs.self_command())
