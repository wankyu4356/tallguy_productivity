"""Updates as the pages see them, and closing the app from outside.

The work is in app/utils/updater.py; this adds when to look, and when not to
install: never in the middle of a clipping.
"""
from __future__ import annotations

import asyncio
import threading

from fastapi import APIRouter
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from pydantic import BaseModel

from app.config import settings
from app.utils import instance, updater
from app.utils.logging import get_logger
from app.utils.paths import licenses_file

logger = get_logger(__name__)
router = APIRouter()

FIRST_LOOK_SECONDS = 45
LOOK_EVERY_HOURS = 6
_NAP_SECONDS = 1800


def _bad(message: str, status: int = 400) -> JSONResponse:
    return JSONResponse({"ok": False, "status": "error", "message": message}, status_code=status)


def busy() -> str:
    """The work an update or a goodbye would cut off, "" when there is none."""
    from app.auto import daily
    if daily.manual_job_running():
        return "지금 하고 있는 클리핑"
    return "자동 클리핑" if daily.running() else ""


def _view() -> dict:
    s = updater.status()
    return {"ok": True, **s, "checked": _when(s["checked_at"]), "auto": settings.UPDATE_CHECK, "busy": busy()}


def _when(iso: str) -> str:
    from datetime import datetime

    from app.auto import daily
    if not iso:
        return ""
    return daily.day_words(datetime.fromisoformat(iso).astimezone(daily.KST), datetime.now(daily.KST))


@router.get("/api/update/status")
async def status():
    return await asyncio.to_thread(_view)


class CheckRequest(BaseModel):
    pass


@router.post("/api/update/check")
async def check(body: CheckRequest):
    await asyncio.to_thread(updater.check)
    return await asyncio.to_thread(_view)


class AutoRequest(BaseModel):
    enabled: bool


@router.post("/api/update/auto")
async def set_auto(body: AutoRequest):
    """Look for new versions by itself, or only when asked."""
    from app.routers import setup
    setup.save_values({"UPDATE_CHECK": "true" if body.enabled else "false"})
    return await asyncio.to_thread(_view)


class InstallRequest(BaseModel):
    version: str        # the one the page showed


@router.post("/api/update/install")
async def install(body: InstallRequest):
    s = await asyncio.to_thread(updater.status)
    if s["kind"] == "source":
        return _bad("소스로 실행 중이에요. 실행.bat이 켤 때마다 최신 코드를 받아요.")
    if not s["available"]:
        return _bad("이미 최신 버전이에요.")
    if s["latest"]["version"] != body.version:
        return _bad("그 사이에 더 새로운 버전이 나왔어요. 화면을 새로 고쳐 주세요.", 409)
    work = await asyncio.to_thread(busy)
    if work:
        return _bad(f"{work}이 끝난 다음에 업데이트할 수 있어요.", 409)
    if not updater.start(s["latest"], settings.PORT, instance.quit_app, busy):
        return _bad("이미 업데이트하고 있어요.", 409)
    logger.info(f"[업데이트] {s['version']} → {body.version} 시작")
    return await asyncio.to_thread(_view)


@router.get("/licenses")
async def licenses():
    if not licenses_file().is_file():
        return PlainTextResponse("소스로 실행 중이에요. 라이선스는 각 패키지에 들어 있어요.", status_code=404)
    return FileResponse(licenses_file(), media_type="text/plain; charset=utf-8")


class QuitRequest(BaseModel):
    force: bool = False


@router.post("/api/app/quit")
async def quit_app(body: QuitRequest):
    """Close the app: how the installer and `--quit` ask for it."""
    work = await asyncio.to_thread(busy)
    if work and not body.force:
        return _bad(f"{work}이 끝나지 않았어요.", 409)
    if not instance.can_quit():
        return _bad("이 실행 방식에서는 창에서 직접 닫아 주세요.")
    logger.info("다른 프로그램의 요청으로 종료합니다")
    threading.Timer(0.3, instance.quit_app).start()     # after this answer is out
    return {"ok": True}


async def watch() -> None:
    """For as long as the app runs (started by app/main.py)."""
    await asyncio.sleep(FIRST_LOOK_SECONDS)
    await asyncio.to_thread(updater.tidy)
    while True:
        if settings.UPDATE_CHECK and updater.kind() != "source" and updater.hours_since_check() >= LOOK_EVERY_HOURS:
            s = await asyncio.to_thread(updater.check)
            if s["available"]:
                logger.info(f"[업데이트] 새 버전 {s['latest']['version']} (지금 {s['version']})")
            elif s["error"]:
                logger.info(f"[업데이트] 확인하지 못함 | {s['error']}")
        await asyncio.sleep(_NAP_SECONDS)
