"""First-run setup and the settings page.

The packaged executable ships without a .env file, so rather than failing at
startup the app sends the user here: a short wizard the first time (Claude API
key, thebell account, the device key file, a few settings), the same page as
a settings screen afterwards. Everything is written to .env next to the app;
on Windows the secrets go to the Credential Manager instead.
"""
from __future__ import annotations

import asyncio
import re
import sys
from pathlib import Path

from fastapi import APIRouter, File, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, JSONResponse, Response
from pydantic import BaseModel

from app.config import DEFAULT_CLAUDE_MODEL, reload_settings, settings
from app.services import claude_models, cost_estimate, device_key, folder_picker, sections, taxonomy
from app.utils import updater
from app.utils.logging import get_logger
from app.utils.paths import app_dir, env_file, licenses_file
from app.utils.templating import create_templates

logger = get_logger(__name__)
router = APIRouter()
templates = create_templates()

# Keys this page manages, in the order .env lists them. Anything else already
# in the file is kept below them untouched.
_MANAGED = ("ANTHROPIC_API_KEY", "CLAUDE_MODEL", "CLAUDE_AUTO_UPDATE", "THEBELL_ID", "THEBELL_PW",
            "THEBELL_DEVICE_KEY", "TOC_INDUSTRIES", "CRAWL_SECTIONS",
            "AUTO_RUN_TIME", "AUTO_MAX_COUNT", "DELIVERY_DIR", "ONBOARDED")
# Written even when empty, so the file shows where they go.
_ALWAYS = ("ANTHROPIC_API_KEY", "CLAUDE_MODEL", "THEBELL_ID", "THEBELL_PW")
_COMMENTS = {
    "CLAUDE_MODEL": "# 고른 모델. CLAUDE_AUTO_UPDATE=true면 새 버전으로 알아서 바뀝니다 (이 줄은 그대로)",
    "THEBELL_ID": "# 더벨 로그인 (입력하면 자동 로그인, 비우면 브라우저에서 직접 로그인)",
    "THEBELL_DEVICE_KEY": "# 더벨 기기 인증키 (ejqpffhrmdls.tbl 내용 — 설정 화면에서 파일로 올리세요)",
    "TOC_INDUSTRIES": "# 목차 업종과 더벨 수집 범위 (설정 화면의 체크박스, 비우면 기본값)",
    "AUTO_RUN_TIME": "# 자동 클리핑 (AUTO_MAX_COUNT: AI 추천 기사 수, 0이면 AI가 정함)",
}
_TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
_MODEL_RE = re.compile(r"^[a-z0-9][a-z0-9.\-]{2,63}$")
# AI 추천 기사 수: 0 lets the model decide; otherwise within these bounds.
COUNT_MIN, COUNT_MAX = 5, 150


def _bad(message: str, status: int = 400) -> JSONResponse:
    return JSONResponse({"ok": False, "status": "error", "message": message}, status_code=status)


class SetupRequest(BaseModel):
    # Empty means "keep what is saved" — the page never shows stored secrets.
    ANTHROPIC_API_KEY: str = ""
    THEBELL_ID: str = ""
    THEBELL_PW: str = ""
    CLAUDE_MODEL: str = ""
    # None means "not on this form"; "" clears DELIVERY_DIR, 0 lets AI decide.
    CLAUDE_AUTO_UPDATE: bool | None = None
    AUTO_RUN_TIME: str | None = None
    AUTO_MAX_COUNT: int | None = None
    DELIVERY_DIR: str | None = None
    ONBOARDED: bool | None = None


def _read_env() -> dict[str, str]:
    path = env_file()
    if not path.exists():
        return {}
    values: dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, val = line.partition("=")
        values[key.strip()] = val.strip().strip('"').strip("'")
    return values


def _protect_secrets(values: dict[str, str]) -> list[str]:
    """Move secrets from .env into the Windows Credential Manager.

    A value leaves .env only after it has been read back from the store
    unchanged, so a failure here costs nothing: the value simply stays where
    it was. Returns the names that were moved.
    """
    from app.config import SECRET_FIELDS
    from app.utils import secrets

    moved = []
    if not secrets.available():
        return moved
    for name in SECRET_FIELDS:
        value = values.get(name, "")
        if value and secrets.store(name, value):
            values[name] = ""
            moved.append(name)
    if moved:
        logger.info(f"Windows 자격 증명 관리자로 옮김: {', '.join(moved)}")
    return moved


def _write_env(updates: dict[str, str], clear: tuple[str, ...] = ()) -> None:
    """Merge `updates` into .env (empty values are ignored), blank the keys in
    `clear`, and keep every key this page doesn't manage."""
    from app.utils import secrets

    values = _read_env()
    values.update({k: v for k, v in updates.items() if v})
    for name in clear:
        values[name] = ""
        secrets.delete(name)      # or the credential store would refill it
    _protect_secrets(values)

    lines = [
        "# 더벨 News Clipper 설정",
        "# 이 파일은 설정 화면에서 자동으로 생성됩니다.",
        "# Windows에서는 API 키·비밀번호·기기 인증키를 자격 증명 관리자에 따로 보관합니다.",
        "",
    ]
    values.setdefault("CLAUDE_MODEL", DEFAULT_CLAUDE_MODEL)
    for key in _MANAGED:
        if key not in values and key not in _ALWAYS:
            continue
        if key in _COMMENTS:
            lines += ["", _COMMENTS[key]]
        lines.append(f"{key}={values.get(key, '')}")
    others = [f"{k}={v}" for k, v in values.items() if k not in _MANAGED]
    if others:
        lines += [""] + others

    path = env_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    logger.info(f"설정 저장: {path}")


def _reload() -> None:
    reload_settings(env_file())


def save_values(updates: dict[str, str]) -> None:
    """Write settings to .env and use them from now on."""
    _write_env(updates)
    _reload()


def _mask(value: str) -> str:
    if not value:
        return ""
    if len(value) <= 12:
        return "•" * len(value)
    return f"{value[:7]}{'•' * 12}{value[-4:]}"


def _page_context() -> dict:
    return {
        "configured": settings.is_configured,
        "onboarded": settings.ONBOARDED,
        "api_key_masked": _mask(settings.ANTHROPIC_API_KEY),
        "thebell_id": settings.THEBELL_ID,
        "has_thebell_pw": bool(settings.THEBELL_PW),
        "device": device_key.describe(settings.THEBELL_DEVICE_KEY),
        "device_file_name": device_key.FILE_NAME,
        "claude_model": claude_models.active(),
        "claude_auto_update": settings.CLAUDE_AUTO_UPDATE,
        "default_model": DEFAULT_CLAUDE_MODEL,
        "model_choices": claude_models.choices(),
        "model_status": claude_models.status(),
        "auto_run_time": settings.AUTO_RUN_TIME,
        "auto_max_count": settings.AUTO_MAX_COUNT,
        "count_min": COUNT_MIN, "count_max": COUNT_MAX,
        "cost": cost_estimate.overview(),
        "delivery_dir": settings.DELIVERY_DIR,
        "can_pick_folder": folder_picker.supported(),
        "industry_catalog": taxonomy.catalog(),
        "section_groups": sections.overview(),
        "is_windows": sys.platform == "win32",
        "release_page": updater.PAGE,
        "has_licenses": licenses_file().is_file(),
        "env_path": str(env_file()),
        "app_dir": str(app_dir()),
    }


@router.get("/setup", response_class=HTMLResponse)
async def setup_page(request: Request, wizard: int = 0):
    ctx = _page_context()
    # The wizard the first time (or on request); the settings sheet afterwards.
    ctx["wizard"] = bool(wizard) or not (settings.is_configured and settings.ONBOARDED)
    return templates.TemplateResponse(request, "setup.html", ctx)


@router.post("/api/setup")
async def save_setup(body: SetupRequest):
    updates = {k: (getattr(body, k) or "").strip()
               for k in ("ANTHROPIC_API_KEY", "THEBELL_ID", "THEBELL_PW", "CLAUDE_MODEL")}
    clear: tuple[str, ...] = ()
    if updates["CLAUDE_MODEL"] and not _MODEL_RE.match(updates["CLAUDE_MODEL"]):
        return _bad(f"모델 이름 형식이 올바르지 않아요 (예: {DEFAULT_CLAUDE_MODEL}).")
    if body.CLAUDE_AUTO_UPDATE is not None:
        updates["CLAUDE_AUTO_UPDATE"] = "true" if body.CLAUDE_AUTO_UPDATE else "false"
    if body.AUTO_RUN_TIME is not None and body.AUTO_RUN_TIME.strip():
        if not _TIME_RE.match(body.AUTO_RUN_TIME.strip()):
            return _bad("자동 클리핑 시각은 24시간 HH:MM 형식이에요 (예: 10:10).")
        updates["AUTO_RUN_TIME"] = body.AUTO_RUN_TIME.strip()
    if body.AUTO_MAX_COUNT is not None:
        n = body.AUTO_MAX_COUNT
        if n and not COUNT_MIN <= n <= COUNT_MAX:
            return _bad(f"추천 기사 수는 {COUNT_MIN}~{COUNT_MAX}건 사이로 정해 주세요 (AI가 정하게 하려면 0).")
        updates["AUTO_MAX_COUNT"] = str(n)
    if body.DELIVERY_DIR is not None:
        if body.DELIVERY_DIR.strip():
            updates["DELIVERY_DIR"] = body.DELIVERY_DIR.strip()
        else:
            clear += ("DELIVERY_DIR",)
    if body.ONBOARDED is not None:
        if body.ONBOARDED and not (updates["ANTHROPIC_API_KEY"] or settings.ANTHROPIC_API_KEY):
            return _bad("Claude API 키를 먼저 입력해 주세요.")
        updates["ONBOARDED"] = "true" if body.ONBOARDED else "false"
    old_time = settings.AUTO_RUN_TIME
    _write_env(updates, clear)
    _reload()
    if settings.AUTO_RUN_TIME != old_time:
        await _follow_new_time()
    return {
        "ok": True,
        "status": "ok",
        "configured": settings.is_configured,
        "onboarded": settings.ONBOARDED,
        "env_path": str(env_file()),
    }


class CheckModelsRequest(BaseModel):
    """Nothing to say, but it has to be said in JSON: another website open in
    the browser can't send that here, and a trial costs money."""


@router.post("/api/setup/models/check")
async def check_models(body: CheckModelsRequest):
    """Look for a newer model version now, trial included when there is one."""
    if not settings.ANTHROPIC_API_KEY:
        return _bad("API 키를 먼저 저장해 주세요.")
    return {"ok": True, **await claude_models.check(force=True)}


# --- cost estimate and folder picker -----------------------------------------

@router.get("/api/setup/cost")
async def cost(count: int | None = None, model: str = ""):
    """Day and month estimates for every model, for `count` picks (0 = AI decides)."""
    if count is not None:
        count = max(0, min(COUNT_MAX, count))
    model = model.strip()
    if model and not _MODEL_RE.match(model):
        model = ""
    return {"ok": True, **cost_estimate.overview(count, model or None)}


class PickFolderRequest(BaseModel):
    start: str = ""          # the folder the dialog opens at


_LOCAL = {"127.0.0.1", "::1", "localhost"}


@router.post("/api/setup/pick-folder")
async def pick_folder(request: Request, body: PickFolderRequest):
    """Open the folder dialog on this PC and return what was chosen. The page
    saves it with the rest of the form; nothing is written here."""
    host = request.client.host if request.client else ""
    if host not in _LOCAL:
        return _bad("폴더 고르기는 이 PC에서 연 화면에서만 쓸 수 있어요.", 403)
    start = body.start.strip()[:400] or settings.DELIVERY_DIR
    result = await run_in_threadpool(folder_picker.pick, "완성본을 복사해 둘 폴더를 골라 주세요.", start)
    if result.status == "picked":
        ok = await run_in_threadpool(deliver_writable, result.path)
        return {"ok": True, "status": "picked", "path": result.path, "writable": ok}
    if result.status == "cancelled":
        return {"ok": True, "status": "cancelled", "message": result.message}
    code = 409 if result.status == "busy" else 200
    return JSONResponse({"ok": False, "status": result.status, "message": result.message},
                        status_code=code)


def deliver_writable(path: str) -> bool:
    from app.auto import deliver
    return deliver.writable(path)


# --- a copy of the app used here before -----------------------------------------

@router.get("/api/setup/older")
async def older_copies():
    from app.services import older_copy
    return {"ok": True, "found": await asyncio.to_thread(older_copy.find)}


@router.post("/api/setup/older/pick")
async def pick_older_copy(request: Request, body: PickFolderRequest):
    """Let the person point at the folder of the older copy."""
    from app.services import older_copy
    host = request.client.host if request.client else ""
    if host not in _LOCAL:
        return _bad("폴더 고르기는 이 PC에서 연 화면에서만 쓸 수 있어요.", 403)
    result = await run_in_threadpool(folder_picker.pick, "전에 쓰던 더벨 News Clipper가 있는 폴더를 골라 주세요.",
                                     body.start.strip()[:400])
    if result.status != "picked":
        return JSONResponse({"ok": result.status == "cancelled", "status": result.status, "message": result.message},
                            status_code=409 if result.status == "busy" else 200)
    about = await asyncio.to_thread(older_copy.look, Path(result.path))
    if about is None:
        return _bad("이 폴더에는 가져올 설정이 없어요. 실행 파일(TheBellNewsClipper.exe)이 있던 폴더를 골라 주세요.")
    return {"ok": True, "status": "picked", "found": [about]}


class OlderCopyRequest(BaseModel):
    path: str


@router.post("/api/setup/older/bring")
async def bring_older_copy(body: OlderCopyRequest):
    """Take over the settings and records of the copy in this folder."""
    from app.services import older_copy
    folder = Path(body.path)
    if not folder.is_absolute() or await asyncio.to_thread(older_copy.describe, folder) is None:
        return _bad("그 폴더에서 설정을 찾지 못했어요. 폴더를 다시 골라 주세요.")
    try:
        if (folder / ".env").is_file():
            save_values(await asyncio.to_thread(older_copy.read_env, folder))
        done = await asyncio.to_thread(older_copy.bring_records, folder)
    except OSError as e:
        logger.error(f"[가져오기] 실패: {type(e).__name__}: {e}")
        return _bad(f"가져오는 중에 문제가 생겼어요 ({e.strerror or type(e).__name__}). 다시 해 주세요.", 500)
    done["brought"].insert(0, "설정")
    done["brought"] += await asyncio.to_thread(older_copy.take_over, folder)
    logger.info(f"[가져오기] {folder} | {', '.join(done['brought'])}"
                + (f" | 못 가져옴: {', '.join(done['left'])}" if done["left"] else ""))
    return {"ok": True, **done, "onboarded": settings.ONBOARDED and settings.is_configured}


# --- thebell device key ------------------------------------------------------

@router.post("/api/setup/device-key")
async def upload_device_key(file: UploadFile = File(...)):
    data = await file.read(device_key.MAX_BYTES + 1)
    try:
        info = device_key.parse(data)
    except ValueError as e:
        return _bad(str(e))
    _write_env({"THEBELL_DEVICE_KEY": info.stored})
    _reload()
    if device_key.served(settings.THEBELL_DEVICE_KEY) != info.served:
        return _bad("인증키를 저장하지 못했어요. 앱 폴더에 쓸 수 있는지 확인해 주세요.", 500)
    notes = []
    name = (file.filename or "").rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
    if name and name.lower() != device_key.FILE_NAME:
        notes.append(f"파일 이름이 {device_key.FILE_NAME} 가 아니에요. 맞는 파일인지 한 번 더 확인해 주세요.")
    if not info.usual_shape:
        notes.append("인증키 모양이 평소와 달라요. 로그인이 안 되면 파일을 다시 확인해 주세요.")
    logger.info(f"기기 인증키 등록 ({len(info.key)}자{', 발급 ' + info.issued.strftime('%Y-%m-%d') if info.issued else ''}"
                f"{', 보안프로그램 표식 포함' if info.marked else ''})")
    return {"ok": True, **device_key.describe(info.stored), "notes": notes}


@router.delete("/api/setup/device-key")
async def delete_device_key():
    _write_env({}, clear=("THEBELL_DEVICE_KEY",))
    _reload()
    logger.info("기기 인증키 삭제")
    return {"ok": True, **device_key.describe("")}


@router.get("/api/setup/device-status")
async def device_status():
    """The stored key (described, never returned) and this PC's security program."""
    from app.services import crawler

    running = await asyncio.to_thread(crawler.cert_agent_running)
    registered = None
    if running:
        key = await asyncio.to_thread(crawler.cert_agent_key)
        registered = bool(key) and key != crawler.CERT_AGENT_NO_KEY
    return {"file": device_key.describe(settings.THEBELL_DEVICE_KEY),
            "agent": {"running": running, "registered": registered}}


# --- team watchlist (the clipping search-query workbook) ---------------------
# The workbook is internal: only the parsed list is kept, on this PC
# (state/watchlist.json), and it goes nowhere but the prompts sent to Claude.

@router.get("/api/setup/watchlist")
async def watchlist_status():
    from app.services import watchlist
    return {"ok": True, **watchlist.summary()}


@router.get("/api/setup/watchlist/template")
async def watchlist_template():
    """A blank workbook to fill in: how-to, 피투자회사 and 검색식 sheets."""
    from urllib.parse import quote

    from app.services import watchlist_template
    data = await asyncio.to_thread(watchlist_template.build)
    name = "관심목록_템플릿.xlsx"
    return Response(data, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f"attachment; filename=\"watchlist-template.xlsx\"; "
                                                    f"filename*=UTF-8''{quote(name)}"})


@router.post("/api/setup/watchlist")
async def upload_watchlist(file: UploadFile = File(...)):
    from app.services import watchlist

    data = await file.read(watchlist.MAX_BYTES + 1)
    try:
        info = await asyncio.to_thread(watchlist.import_workbook, data, file.filename or "")
    except ValueError as e:
        return _bad(str(e))
    except OSError as e:
        logger.error(f"관심 목록 저장 실패: {e}")
        return _bad("목록을 저장하지 못했어요. 앱 폴더에 쓸 수 있는지 확인해 주세요.", 500)
    return {"ok": True, **info}


@router.delete("/api/setup/watchlist")
async def delete_watchlist():
    from app.services import watchlist
    watchlist.clear()
    logger.info("관심 목록 삭제")
    return {"ok": True, **watchlist.summary()}


# --- what the table of contents and the crawl cover ---------------------------
# Two sets of checkboxes on the settings page: the industries that get their
# own heading, and the thebell list areas a run reads.

class CoverageRequest(BaseModel):
    # None means "not on this form".
    industries: list[str] | None = None
    sections: list[str] | None = None


def _coverage() -> dict:
    toc = taxonomy.current()
    return {
        "ok": True,
        "industries": [i.code for i in toc.industries],
        "industry_defaults": [i.code for i in taxonomy.DEFAULT_INDUSTRIES],
        "sections": sorted(sections.selected_codes()),
        "section_defaults": sorted(sections.DEFAULT_CODES),
        "plan": [label for label, _ in sections.plan()],
    }


@router.get("/api/setup/coverage")
async def coverage_status():
    return _coverage()


@router.post("/api/setup/coverage")
async def save_coverage(body: CoverageRequest):
    updates: dict[str, str] = {}
    clear: tuple[str, ...] = ()
    if body.industries is not None:
        known = {i.code for i in taxonomy.INDUSTRIES}
        unknown = [c for c in body.industries if c not in known]
        if unknown:
            return _bad(f"모르는 업종이에요: {', '.join(unknown[:3])}")
        value = taxonomy.selection_value(body.industries)
        if value:
            updates["TOC_INDUSTRIES"] = value
        else:
            clear += ("TOC_INDUSTRIES",)
    if body.sections is not None:
        unknown = [c for c in body.sections if c not in sections.AREA_CODES]
        if unknown:
            return _bad(f"모르는 더벨 섹션이에요: {', '.join(unknown[:3])}")
        if not body.sections:
            return _bad("더벨 섹션을 하나 이상 골라 주세요.")
        value = sections.selection_value(body.sections)
        if value:
            updates["CRAWL_SECTIONS"] = value
        else:
            clear += ("CRAWL_SECTIONS",)
    if updates or clear:
        _write_env(updates, clear)
        _reload()
        toc = taxonomy.current()
        logger.info(f"목차 업종 {len(toc.industries)}개 · 더벨 {len(sections.plan())}개 목록으로 저장")
    return _coverage()


# --- the daily unattended run and start-at-sign-in ---------------------------

class ScheduleRequest(BaseModel):
    enabled: bool
    time: str | None = None


async def _follow_new_time() -> None:
    """The set time changed: a run that is on moves to it."""
    from app.auto import schedule
    if schedule.available() and schedule.enabled():
        await asyncio.to_thread(schedule.turn_on)


async def _schedule_view(status: dict | None = None) -> dict:
    """What the switch shows: the daily run in words, and what the Task
    Scheduler says about it."""
    from app.auto import daily, schedule
    from app.utils import autostart
    status = status or await asyncio.to_thread(schedule.status)
    if status["enabled"] and not status["error"] and not status["registered"]:
        # Someone or something removed the tasks: put them back.
        await asyncio.to_thread(schedule.sync)
        status = await asyncio.to_thread(schedule.status)
    view = await asyncio.to_thread(daily.overview)
    return {"ok": True, **view, "registered": status["registered"], "problem": status["problem"],
            "autostart": autostart.is_enabled()}


@router.get("/api/setup/schedule")
async def schedule_status():
    return await _schedule_view()


@router.post("/api/setup/schedule")
async def set_schedule(body: ScheduleRequest):
    """Turn the daily run on or off, at `time` if given."""
    from app.auto import schedule

    run_time = (body.time or "").strip()
    if run_time:
        if not _TIME_RE.match(run_time):
            return _bad("자동 클리핑 시각은 24시간 HH:MM 형식이에요 (예: 10:10).")
        save_values({"AUTO_RUN_TIME": run_time})
    if not schedule.available():
        return _bad("자동 클리핑 예약은 Windows에서만 할 수 있어요.")
    status = await asyncio.to_thread(schedule.turn_on if body.enabled else schedule.turn_off)
    logger.info(f"매일 자동 실행: {'켬 · 평일 ' + settings.AUTO_RUN_TIME if body.enabled else '끔'}")
    return await _schedule_view(status)


class ToggleRequest(BaseModel):
    enabled: bool


@router.get("/api/setup/autostart")
async def autostart_status():
    from app.utils import autostart
    return {"available": autostart.available(), "enabled": autostart.is_enabled()}


@router.post("/api/setup/autostart")
async def set_autostart(body: ToggleRequest):
    from app.utils import autostart
    if not autostart.available():
        return _bad("Windows 시작 시 실행은 Windows에서만 설정할 수 있어요.")
    ok = await asyncio.to_thread(autostart.set_enabled, body.enabled)
    if not ok:
        return _bad("설정을 바꾸지 못했어요. 다시 시도해 주세요.", 500)
    return {"ok": True, "available": True, "enabled": body.enabled}


class TestRequest(BaseModel):
    """A key/model pair to verify — falls back to what is already saved."""
    ANTHROPIC_API_KEY: str = ""
    CLAUDE_MODEL: str = ""


def _probe(api_key: str, model: str) -> tuple[bool, str]:
    """Send the cheapest possible request to confirm the credentials work."""
    import anthropic

    client = anthropic.Anthropic(api_key=api_key)
    try:
        client.messages.create(
            model=model,
            max_tokens=1,
            messages=[{"role": "user", "content": "hi"}],
        )
        return True, f"연결됐어요 · {model}"
    except anthropic.AuthenticationError:
        return False, "API 키가 올바르지 않아요. 다시 확인해 주세요."
    except anthropic.PermissionDeniedError:
        return False, "이 API 키로는 접근할 수 없어요. 권한을 확인해 주세요."
    except anthropic.NotFoundError:
        return False, f"모델을 찾을 수 없어요: {model}"
    except anthropic.RateLimitError:
        return True, "키는 정상이지만 지금 요청이 몰려 있어요. 잠시 후 사용하세요."
    except anthropic.BadRequestError:
        # The key got past authentication (that would be a 401); only this
        # one-token probe was refused, which says nothing about real requests.
        return True, f"연결됐어요 · {model}"
    except anthropic.APIConnectionError:
        return False, "인터넷에 연결되지 않았어요."
    except Exception as e:  # noqa: BLE001 - surface anything else verbatim
        return False, f"확인 실패: {type(e).__name__}"


@router.post("/api/setup/test")
async def test_connection(body: TestRequest):
    api_key = body.ANTHROPIC_API_KEY.strip() or settings.ANTHROPIC_API_KEY
    model = body.CLAUDE_MODEL.strip() or claude_models.active()
    if not api_key:
        return {"ok": False, "message": "먼저 API 키를 입력해 주세요."}

    ok, message = await asyncio.to_thread(_probe, api_key, model)
    logger.info(f"연결 테스트: {'성공' if ok else '실패'} — {message}")
    return {"ok": ok, "message": message}
