"""The daily unattended run as the pages see it: how it stands, start it now,
open what it made. The clock itself is app/auto/daily.py."""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel

from app.auto import daily, state
from app.utils.logging import get_logger

logger = get_logger(__name__)
router = APIRouter(prefix="/api/auto")

START_WAIT = 20.0


def _bad(message: str, status: int = 400) -> JSONResponse:
    return JSONResponse({"ok": False, "status": "error", "message": message}, status_code=status)


@router.get("/status")
async def status():
    return {"ok": True, **await asyncio.to_thread(daily.overview)}


class RunRequest(BaseModel):
    trial: bool = False         # all the way through, but deliver and notify nothing


@router.post("/run")
async def run_now(body: RunRequest):
    """Start the unattended run because a person asked: holidays and an
    already finished day don't matter then (the page has asked about those)."""
    view = await asyncio.to_thread(daily.overview)
    if view["running"]:
        return _bad("자동 클리핑이 이미 돌고 있어요.", 409)
    if view["blockers"]:
        return _bad(" · ".join(b["text"] for b in view["blockers"]) + ". 설정에서 먼저 채워 주세요.")
    if daily.manual_job_running():
        return _bad("지금 하고 있는 클리핑이 끝난 다음에 시작할 수 있어요.", 409)
    try:
        process = await asyncio.to_thread(daily.start_run, "--force", *(["--dry-run"] if body.trial else []))
    except OSError as e:
        logger.error(f"[자동] 시작하지 못함 | {e}")
        return _bad(f"실행을 시작하지 못했어요 ({e.strerror or type(e).__name__}).", 500)
    # Answer once it is really under way, or has already given up.
    waited = 0.0
    while waited < START_WAIT and process.poll() is None and not await asyncio.to_thread(state.progress):
        await asyncio.sleep(0.25)
        waited += 0.25
    return {"ok": True, **await asyncio.to_thread(daily.overview)}


def _result(trial: bool) -> dict:
    return state.read_trial() if trial else state.read_status()


@router.get("/file/{kind}")
async def result_file(kind: str, trial: bool = False):
    path = daily.result_files(_result(trial)).get(kind)
    if not path:
        return _bad("파일을 찾지 못했어요. 옮겼거나 지웠을 수 있어요.", 404)
    return FileResponse(path, filename=path.name,
                        content_disposition_type="inline" if kind == "pdf" else "attachment")


class OpenFolderRequest(BaseModel):
    trial: bool = False


@router.post("/open-folder")
async def open_folder(body: OpenFolderRequest):
    """Show the finished files in Explorer: where they were delivered to, or
    the archive."""
    last = _result(body.trial)
    folders = [Path(last[k]) for k in ("delivered_to", "archive") if last.get(k)]
    folder = next((f for f in folders if f.is_dir()), None)
    if folder is None:
        return _bad("폴더를 찾지 못했어요. 옮겼거나 지웠을 수 있어요.", 404)
    if sys.platform != "win32":
        return _bad(f"폴더 열기는 Windows에서만 돼요: {folder}")
    await asyncio.to_thread(os.startfile, str(folder))      # noqa: S606 - a folder the app made
    return {"ok": True}
