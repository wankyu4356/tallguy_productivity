import asyncio
import os
import shutil
import time
import webbrowser
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from app.config import settings
from app.models.schemas import SessionState
from app.clawd import companion
from app.routers import (auto as auto_router, clawd as clawd_router, clipper, health, report, setup as setup_router,
                         update as update_router)
from app.services import claude_models
from app.services.browser import BrowserManager
from app.utils.local_only import LocalOnly
from app.utils.logging import setup_logging, get_logger
from app.utils.paths import app_dir, resource_path
from app.utils.templating import create_templates
from app.version import VERSION

logger = get_logger(__name__)

# In-memory session store
sessions: dict[str, SessionState] = {}

# Browser manager singleton
browser_manager = BrowserManager()


def load_pending_review() -> dict | None:
    """Bring a draft the unattended run held for review into this app.

    Returns {"session_id", "url", "run_date", "reasons"} for the home page, or
    None when nothing is waiting."""
    try:
        from app.auto import state
        found = state.load_pending()
    except Exception as e:
        logger.debug(f"검수 대기 건 확인 실패: {e}")
        return None
    if not found:
        return None
    session, meta = found
    sessions.setdefault(session.session_id, session)
    page = "review-index" if meta.get("at") == "index" else "review"
    return {"session_id": session.session_id, "url": f"/{page}/{session.session_id}",
            "run_date": meta.get("run_date", ""), "reasons": meta.get("reasons", []),
            "at": meta.get("at", "")}


def cleanup_old_sessions():
    """Remove output directories older than CLEANUP_HOURS."""
    if not settings.OUTPUT_DIR.exists():
        return
    cutoff = time.time() - settings.CLEANUP_HOURS * 3600
    for p in settings.OUTPUT_DIR.iterdir():
        if p.is_dir() and p.name != ".gitkeep" and p.stat().st_mtime < cutoff:
            shutil.rmtree(p, ignore_errors=True)
            logger.info(f"Cleaned up old session: {p.name}")


@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_logging(settings.LOG_LEVEL, log_dir=settings.LOG_DIR, keep_days=settings.LOG_KEEP_DAYS)

    # A missing API key is recoverable: the app boots and sends the user to the
    # /setup page instead of dying before the window opens (which, in the
    # packaged executable, would just flash a console and vanish).
    for err in settings.validate_required():
        logger.warning(f"Configuration incomplete: {err} — /setup 페이지로 안내합니다.")

    logger.info(f"작업 폴더: {app_dir()}")
    settings.OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    cleanup_old_sessions()

    await browser_manager.start()
    logger.info("Application started")

    # --background (start at sign-in) stays in the tray without a window.
    url = f"http://localhost:{settings.PORT}"
    if os.environ.get("CLIPPER_OPEN_BROWSER", "1") != "0":
        logger.info(f"Opening browser: {url}")
        webbrowser.open(url)

    from app.auto import daily
    watchers = [asyncio.create_task(w()) for w in (claude_models.watch, daily.watch, update_router.watch)]
    him = companion.begin(url, lambda: sessions) if companion.possible() else None
    yield
    for w in watchers:
        w.cancel()
    if him:
        await asyncio.to_thread(him.close)
    await browser_manager.stop()
    logger.info("Application stopped")


app = FastAPI(title="더벨 News Clipper", lifespan=lifespan)
app.add_middleware(LocalOnly)

app.mount(
    "/static",
    StaticFiles(directory=resource_path("app", "static")),
    name="static",
)
templates = create_templates()

app.include_router(health.router)


@app.get("/api/ping")
async def ping():
    """Lets a second copy of the app find this one (app/utils/instance.py), and
    a page see that an update is through."""
    return {"app": "TheBellNewsClipper", "pid": os.getpid(), "version": VERSION}

app.include_router(setup_router.router)
app.include_router(auto_router.router)
app.include_router(clawd_router.router)
app.include_router(update_router.router)
app.include_router(report.router)
app.include_router(clipper.router)


@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    # First run (or an update that added setup steps): the setup wizard first.
    if not settings.is_configured or not settings.ONBOARDED:
        return RedirectResponse("/setup", status_code=307)

    from app.services import sections
    from app.services.business_day import get_clipping_window
    date_from, date_to = get_clipping_window()
    return templates.TemplateResponse(request, "index.html", {
        "date_from": date_from,
        "date_to": date_to,
        "date_from_str": date_from.strftime("%Y-%m-%dT%H:%M"),
        "date_to_str": date_to.strftime("%Y-%m-%dT%H:%M"),
        "sessions": sessions,
        "pending_review": load_pending_review(),
        "auto": _auto_overview(),
        "update": _newer_version(),
        "watchlist": _watchlist_summary(),
        "crawl_groups": {g["name"]: g for g in sections.overview()},
    })


def _auto_overview() -> dict | None:
    """The daily run in words (the home page shows its card from this)."""
    try:
        from app.auto import daily
        return daily.overview()
    except Exception as e:      # the home page must open regardless
        logger.warning(f"자동 실행 상태 확인 실패: {type(e).__name__}: {e}")
        return None


def _newer_version() -> dict | None:
    """The version to update to, None when this is the newest (or runs from source)."""
    from app.utils import updater
    s = updater.status()
    return s["latest"] if s["available"] and s["kind"] != "source" else None


def _watchlist_summary() -> dict:
    """Whether the team's watchlist is loaded (the home page nudges if not)."""
    try:
        from app.services import watchlist
        return watchlist.summary()
    except Exception as e:      # the home page must open regardless
        logger.debug(f"관심 목록 상태 확인 실패: {e}")
        return {"loaded": True}
