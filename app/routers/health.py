import asyncio
import shutil

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from app.config import settings
from app.services import checkup
from app.utils.templating import create_templates

router = APIRouter()
templates = create_templates()


@router.get("/health")
async def health_check():
    """Machine-readable status (for scripts); people use /check."""
    env_errors = settings.validate_required()

    disk = shutil.disk_usage(str(settings.OUTPUT_DIR) if settings.OUTPUT_DIR.exists() else ".")
    disk_free_gb = round(disk.free / (1024**3), 2)

    checks = {
        "thebell_credentials": settings.has_thebell_credentials,
        "anthropic_api_key": not any("ANTHROPIC" in e for e in env_errors),
        "output_dir_exists": settings.OUTPUT_DIR.exists(),
        "disk_free_gb": disk_free_gb,
        "disk_ok": disk_free_gb > 0.5,
    }

    # The thebell account is optional (one can log in by hand), so it is
    # reported but doesn't make the status an error.
    all_ok = all(checks[k] for k in ("anthropic_api_key", "output_dir_exists", "disk_ok"))

    return {
        "status": "ok" if all_ok else "error",
        "checks": checks,
        "errors": env_errors if env_errors else None,
    }


@router.get("/check", response_class=HTMLResponse)
async def check_page(request: Request):
    report = await asyncio.to_thread(checkup.run)
    return templates.TemplateResponse(request, "check.html", {"report": report})


@router.get("/api/check")
async def check_api():
    return await asyncio.to_thread(checkup.run)


@router.post("/api/check/thebell")
async def check_thebell():
    ok, message = await asyncio.to_thread(checkup.thebell_live)
    return {"ok": ok, "message": message}
