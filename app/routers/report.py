"""버그 신고: the page that writes a bug report mail, and its draft files."""
from __future__ import annotations

import sys

from fastapi import APIRouter, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, JSONResponse, Response
from pydantic import BaseModel, Field

from app.services import bug_report
from app.utils.templating import create_templates

router = APIRouter()
templates = create_templates()

_LOCAL = {"127.0.0.1", "::1", "localhost"}


class Draft(BaseModel):
    summary: str = Field("", max_length=300)
    details: str = Field("", max_length=5000)
    where: str = Field("", max_length=40)
    diagnostics: bool = True


def _check(body: Draft) -> str:
    if not body.summary.strip():
        return "무슨 문제가 있었는지 한 줄로 적어 주세요."
    if body.where and body.where not in bug_report.WHERE:
        return "어디서 생겼는지 목록에서 골라 주세요."
    return ""


def _bad(message: str, status: int = 400) -> JSONResponse:
    return JSONResponse({"ok": False, "message": message}, status_code=status)


@router.get("/report", response_class=HTMLResponse)
async def report_page(request: Request):
    diag = await run_in_threadpool(bug_report.diagnostics)
    full = await run_in_threadpool(bug_report.diagnostics, True)
    return templates.TemplateResponse(request, "report.html", {
        "to": bug_report.recipient(),
        "prefix": bug_report.SUBJECT_PREFIX,
        "where": bug_report.WHERE,
        "diag": diag,
        "diag_full": full,
        "is_windows": sys.platform == "win32",
    })


@router.post("/api/report/eml")
async def report_eml(body: Draft):
    """The draft as a file, for mail programs this PC can't be asked to open."""
    if msg := _check(body):
        return _bad(msg)
    data = await run_in_threadpool(bug_report.eml, body.summary, body.details, body.where, body.diagnostics)
    return Response(data, media_type="message/rfc822", headers={
        "Content-Disposition": 'attachment; filename="bug-report.eml"'})


@router.post("/api/report/draft")
async def report_draft(request: Request, body: Draft):
    """Open the draft in this PC's mail program (Outlook), diagnostics attached."""
    if (request.client.host if request.client else "") not in _LOCAL:
        return _bad("이 PC에서 연 화면에서만 쓸 수 있어요.", 403)
    if msg := _check(body):
        return _bad(msg)
    data = await run_in_threadpool(bug_report.eml, body.summary, body.details, body.where, body.diagnostics)
    opened = await run_in_threadpool(bug_report.open_draft, data)
    return {"ok": True, "opened": opened}
