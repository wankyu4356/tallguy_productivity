"""환경 점검: whether this PC and these settings are ready, in plain words.

Every check here is local and quick — settings, folders, the Task Scheduler,
the security program on 127.0.0.1. The two that leave the PC (Claude and
thebell's login page) run only when someone presses their button.
"""
from __future__ import annotations

import os
import re
import shutil
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

from app.config import settings
from app.utils.logging import get_logger
from app.utils.paths import env_file

logger = get_logger(__name__)

OK, WARN, ERROR, INFO = "ok", "warn", "error", "info"
GROUPS = ("설정", "이 PC", "자동 실행", "접속")
MIN_FREE_MB = 500


@dataclass
class Check:
    key: str
    group: str
    label: str
    status: str
    detail: str
    fix: str = ""         # what to do about it, when there is something to do
    href: str = ""        # where to do it
    action: str = ""      # a live test the page offers ("claude", "thebell")


# --- settings ---------------------------------------------------------------

def _claude() -> Check:
    if not settings.ANTHROPIC_API_KEY:
        return Check("claude", "설정", "Claude API 키", ERROR,
                     "키가 없어서 기사 추천과 분류를 할 수 없어요.",
                     "설정 1단계에서 API 키를 넣어 주세요.", "/setup#step-1")
    return Check("claude", "설정", "Claude API 키", OK, "등록됨", href="/setup#step-1")


def _model() -> Check:
    from app.services import claude_models

    s = claude_models.status()
    fix = "설정 1단계에서 다른 모델을 고를 수 있어요." if s["newer"] or s["kind"] == ERROR else ""
    return Check("model", "설정", "Claude 모델", s["kind"], f"{s['name']} · {s['text']}", fix, "/setup#step-1")


def _thebell_account() -> Check:
    user = settings.THEBELL_ID
    masked = (user[:3] + "•" * max(len(user) - 3, 2)) if user else ""
    if settings.has_thebell_credentials:
        return Check("account", "설정", "더벨 계정", OK, f"아이디 {masked} · 비밀번호 저장됨",
                     href="/setup#step-2")
    what = "비밀번호가" if user else "아이디·비밀번호가"
    return Check("account", "설정", "더벨 계정", WARN,
                 f"{what} 없어요. 수집할 때마다 브라우저에서 직접 로그인해야 하고, 자동 실행은 멈춰요.",
                 "설정 2단계에서 저장해 주세요.", "/setup#step-2")


def _device() -> Check:
    from app.services import crawler, device_key

    label = "기기 인증"
    if settings.has_device_key:
        d = device_key.describe(settings.THEBELL_DEVICE_KEY)
        detail = "올려 둔 인증 파일로 로그인해요" + (f" · 발급 {d['issued']}" if d["issued"] else "")
        if d["usual_shape"]:
            return Check("device", "설정", label, OK, detail, href="/setup#step-3")
        return Check("device", "설정", label, WARN, detail + " · 인증키 모양이 평소와 달라요",
                     "로그인이 안 되면 원래 PC의 ejqpffhrmdls.tbl 파일을 다시 올려 주세요.", "/setup#step-3")
    if crawler.cert_agent_running():
        key = crawler.cert_agent_key()
        if key and key != crawler.CERT_AGENT_NO_KEY:
            return Check("device", "설정", label, OK, "이 PC의 더벨 보안 프로그램으로 로그인해요",
                         href="/setup#step-3")
        return Check("device", "설정", label, WARN,
                     "보안 프로그램은 있지만 이 PC가 아직 더벨에 등록되지 않았어요.",
                     "평소 쓰는 Edge에서 더벨에 한 번 로그인하거나, 원래 PC의 인증 파일을 올려 주세요.",
                     "/setup#step-3")
    return Check("device", "설정", label, ERROR,
                 "인증 파일도, 더벨 보안 프로그램도 없어요. 대부분의 계정은 로그인하지 못해요.",
                 f"설정 3단계에서 원래 PC의 {device_key.FILE_NAME} 파일을 올려 주세요.", "/setup#step-3")


def _watchlist() -> Check:
    from app.services import watchlist

    s = watchlist.summary()
    if not s.get("loaded"):
        return Check("watchlist", "설정", "관심 목록", WARN,
                     "팀 검색식 엑셀이 없어요. 피투자회사 기사를 이름으로 알아보지 못해요.",
                     "설정 4단계에서 엑셀을 올려 주세요 (템플릿도 받을 수 있어요).", "/setup#step-4")
    c = s["counts"]
    when = (s.get("imported_at") or "")[:10]
    detail = f"회사 {c['companies']}곳 · 파트너 {c['partners']}곳 · NPL 투자사 {c['npl_peers']}곳"
    return Check("watchlist", "설정", "관심 목록", OK, detail + (f" · {when} 등록" if when else ""),
                 href="/setup#step-4")


def _coverage() -> Check:
    from app.services import sections, taxonomy

    chosen = taxonomy.current().industries
    plan = sections.plan()
    areas = sections.selected_codes()
    return Check("coverage", "설정", "목차 업종 · 수집 범위", INFO,
                 f"업종 {len(chosen)}개 · 더벨 {len(areas)}개 분야 ({len(plan)}개 목록)",
                 href="/setup#step-5")


def _pick_count() -> Check:
    n = settings.AUTO_MAX_COUNT
    detail = (f"AI가 약 {n}개를 골라요 (관심 목록 회사 기사는 개수와 상관없이 포함)" if n > 0
              else "AI가 필요한 만큼 골라요 (관심 목록 회사 기사는 항상 포함)")
    try:
        from app.services import cost_estimate
        cur = cost_estimate.overview()["current"]
        if cur.get("known"):
            detail += f" · 예상 비용 {cur['text']}"
    except Exception:           # advisory: the check list must still render
        pass
    return Check("count", "설정", "AI 추천 기사 수", INFO, detail, href="/setup#step-6")


# --- this PC -----------------------------------------------------------------

_VERSION_DIR = re.compile(r"^\d+(\.\d+){3}$")


def find_edge() -> tuple[Path | None, str]:
    """Microsoft Edge on this PC and its version ("" when unknown)."""
    if sys.platform == "win32":
        roots = [os.environ.get(v) for v in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA")]
        for root in filter(None, roots):
            app = Path(root) / "Microsoft" / "Edge" / "Application"
            exe = app / "msedge.exe"
            if exe.exists():
                versions = sorted((d.name for d in app.iterdir() if d.is_dir() and _VERSION_DIR.match(d.name)),
                                  key=lambda v: tuple(int(x) for x in v.split(".")))
                return exe, versions[-1] if versions else ""
        return None, ""
    for name in ("microsoft-edge", "microsoft-edge-stable", "msedge"):
        found = shutil.which(name)
        if found:
            return Path(found), ""
    return None, ""


def _app_version() -> Check:
    from app.utils import updater

    name, href = "앱 버전", "/setup#update"
    s = updater.status()
    if s["available"] and s["kind"] != "source":
        return Check("version", "이 PC", name, WARN, f"{s['version']} · 새 버전 {s['latest']['version']}이 나왔어요",
                     "설정의 업데이트에서 한 번에 바꿀 수 있어요.", href)
    detail = {"installed": s["version"], "portable": f"{s['version']} · 설치하지 않은 실행 파일",
              "source": f"{s['version']} · 소스로 실행 중"}[s["kind"]]
    if s["error"]:
        return Check("version", "이 PC", name, INFO, f"{detail} · 새 버전 확인 실패: {s['error']}", href=href)
    return Check("version", "이 PC", name, OK, detail + (" · 최신" if s["checked_at"] else ""), href=href)


def _edge() -> Check:
    exe, version = find_edge()
    if exe:
        return Check("edge", "이 PC", "Microsoft Edge", OK,
                     "설치됨" + (f" · 버전 {version}" if version else ""))
    return Check("edge", "이 PC", "Microsoft Edge", ERROR,
                 "Edge를 찾지 못했어요. 더벨 기사는 Edge로 읽어요.",
                 "Microsoft Edge를 설치해 주세요 (Windows에는 보통 기본으로 있어요).")


def _writable(folder: Path) -> bool:
    try:
        folder.mkdir(parents=True, exist_ok=True)
        probe = folder / ".write_test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        return True
    except OSError:
        return False


def _free_mb(folder: Path) -> int | None:
    try:
        target = folder if folder.exists() else Path(folder.anchor or ".")
        return shutil.disk_usage(str(target)).free // (1024 * 1024)
    except OSError:
        return None


def _folder(key: str, label: str, folder: Path, what: str) -> Check:
    if not _writable(folder):
        return Check(key, "이 PC", label, ERROR, f"쓸 수 없어요: {folder}",
                     "폴더 권한을 확인하거나 프로그램을 쓰기 가능한 폴더로 옮겨 주세요.")
    free = _free_mb(folder)
    space = f" · 여유 {free / 1024:.1f}GB" if free is not None else ""
    if free is not None and free < MIN_FREE_MB:
        return Check(key, "이 PC", label, WARN, f"{folder}{space}",
                     f"디스크 공간이 {MIN_FREE_MB}MB보다 적어요. {what}이 끝까지 저장되지 않을 수 있어요.")
    return Check(key, "이 PC", label, OK, f"{folder}{space}")


def _delivery() -> Check:
    from app.auto import deliver

    if not settings.DELIVERY_DIR:
        return Check("delivery", "이 PC", "완성본 복사 폴더", INFO,
                     "정하지 않았어요. 완성본은 보관 폴더에만 남아요.", href="/setup#step-6")
    if deliver.writable(settings.DELIVERY_DIR):
        return Check("delivery", "이 PC", "완성본 복사 폴더", OK, settings.DELIVERY_DIR, href="/setup#step-6")
    return Check("delivery", "이 PC", "완성본 복사 폴더", ERROR, f"쓸 수 없어요: {settings.DELIVERY_DIR}",
                 "공유 폴더가 연결돼 있는지, 쓰기 권한이 있는지 확인해 주세요.", "/setup#step-6")


def _output() -> Check:
    return _folder("output", "결과 폴더", Path(settings.OUTPUT_DIR), "결과 파일")


def _archive() -> Check:
    return _folder("archive", "보관 폴더", Path(settings.ARCHIVE_DIR), "자동 실행 결과")


def _settings_file() -> Check:
    path = env_file()
    if _writable(path.parent):
        return Check("envfile", "이 PC", "설정 파일", OK, str(path))
    return Check("envfile", "이 PC", "설정 파일", ERROR, f"쓸 수 없어요: {path}",
                 "프로그램 폴더를 문서·바탕 화면처럼 쓰기 가능한 곳으로 옮겨 주세요.")


# --- unattended run ------------------------------------------------------------

def _schedule() -> Check:
    from app.auto import daily, schedule

    name, href = "매일 자동 클리핑", "/setup#step-6"
    s, v = schedule.status(), daily.overview()
    if not s["available"]:
        return Check("schedule", "자동 실행", name, INFO, "Windows에서만 쓸 수 있어요.")
    if not s["enabled"]:
        return Check("schedule", "자동 실행", name, INFO, "꺼져 있어요.",
                     "설정에서 스위치를 켜야 정한 시각에 실행돼요.", href)
    when = f"다음 실행: {v['next']['text']}" if v["next"] else f"평일 {s['time']}"
    if v["blockers"]:
        return Check("schedule", "자동 실행", name, ERROR, when,
                     " · ".join(b["text"] for b in v["blockers"]) + ". 채워야 실행돼요.", v["blockers"][0]["href"])
    if s["error"]:
        return Check("schedule", "자동 실행", name, WARN,
                     f"{when} · 작업 스케줄러를 쓸 수 없어 앱이 직접 시각을 지켜요 ({s['error']})",
                     "앱이 트레이에 떠 있어야 해요. 'Windows 시작 시 켜기'를 켜 두세요.", href)
    if s["problem"]:
        return Check("schedule", "자동 실행", name, WARN, f"{when} · 지난번 작업 스케줄러 결과: {s['problem']}",
                     "앱이 트레이에 떠 있으면 대신 시작해요. 스위치를 껐다 켜면 다시 등록해요.", href)
    return Check("schedule", "자동 실행", name, OK, when, href=href)


def _autostart() -> Check:
    from app.utils import autostart

    if not autostart.available():
        return Check("autostart", "자동 실행", "Windows 시작 시 켜기", INFO, "Windows에서만 쓸 수 있어요.")
    on = autostart.is_enabled()
    return Check("autostart", "자동 실행", "Windows 시작 시 켜기", OK if on else INFO,
                 "켜져 있어요 (트레이에서 기다려요)" if on else "꺼져 있어요.",
                 "" if on else "설정 6단계에서 켤 수 있어요.", "/setup#step-6")


def _notify() -> Check:
    from app.auto import notify

    channels = {"webhook": "Teams/Slack 웹훅", "mail": "메일"}
    on = [channels[c] for c in notify.configured()]
    if on:
        return Check("notify", "자동 실행", "결과 알림", OK, " · ".join(on))
    return Check("notify", "자동 실행", "결과 알림", INFO,
                 "트레이의 Clawd와 첫 화면이 알려 드려요. 메일·Teams/Slack 알림은 없어요.",
                 "메일이나 메신저로도 받으려면 실행 파일 옆 .env에 적어요 (README의 '전달·알림' 참고).")


_RUN_WORDS = {"delivered": (OK, "전달까지 끝났어요"), "held": (WARN, "검토를 기다리고 있어요"),
              "failed": (ERROR, "실패했어요"), "skipped": (INFO, "건너뛰었어요")}


def _last_run() -> Check:
    from app.auto import state

    s = state.read_status()
    if not s:
        return Check("lastrun", "자동 실행", "마지막 자동 실행", INFO, "아직 기록이 없어요.")
    status, words = _RUN_WORDS.get(s.get("status", ""), (INFO, s.get("status", "")))
    when = (s.get("finished") or s.get("run_date") or "")[:16].replace("T", " ")
    detail = f"{when} · {words}" if when else words
    reasons = s.get("reasons") or []
    fix = reasons[0] if reasons and status in (WARN, ERROR) else ""
    return Check("lastrun", "자동 실행", "마지막 자동 실행", status, detail, fix,
                 "/" if status == WARN else "")


# --- the two that go out -------------------------------------------------------

def _online() -> list[Check]:
    return [
        Check("claude-live", "접속", "Claude 연결", INFO, "버튼을 누르면 실제로 한 번 물어봐요.",
              action="claude"),
        Check("thebell-live", "접속", "더벨 접속", INFO,
              "버튼을 누르면 로그인 화면을 열어 보고 바뀐 곳이 없는지 봐요 (로그인은 하지 않아요).",
              action="thebell"),
    ]


_CHECKS = (_claude, _model, _thebell_account, _device, _watchlist, _coverage, _pick_count,
           _app_version, _edge, _output, _archive, _delivery, _settings_file,
           _schedule, _autostart, _notify, _last_run)


def run() -> dict:
    """Every local check, grouped, with a one-line verdict."""
    checks: list[Check] = []
    for fn in _CHECKS:
        try:
            checks.append(fn())
        except Exception as e:      # one broken check must not hide the others
            name = fn.__name__.strip("_")
            logger.warning(f"환경 점검 '{name}' 실패: {type(e).__name__}: {e}")
            checks.append(Check(name, "이 PC", name, WARN, f"확인하지 못했어요 ({type(e).__name__})"))
    checks += _online()
    errors = sum(c.status == ERROR for c in checks)
    warns = sum(c.status == WARN for c in checks)
    if errors:
        verdict = f"꼭 고쳐야 할 게 {errors}개 있어요"
    elif warns:
        verdict = f"쓸 수는 있어요. 확인해 볼 게 {warns}개 있어요"
    else:
        verdict = "모두 준비됐어요"
    return {
        "verdict": verdict,
        "counts": {"error": errors, "warn": warns,
                   "ok": sum(c.status == OK for c in checks)},
        "groups": [{"name": g, "checks": [asdict(c) for c in checks if c.group == g]} for g in GROUPS],
    }


def thebell_live() -> tuple[bool, str]:
    """Open thebell's login page (nothing is submitted) and compare it with what
    the login code expects."""
    from app.services import crawler

    try:
        missing = crawler.check_login_contract()
    except Exception as e:
        return False, f"더벨에 접속하지 못했어요: {e}"
    if missing:
        return False, "로그인 화면이 바뀌었어요 (없어진 항목: " + ", ".join(missing) + "). 자동 로그인이 안 될 수 있어요."
    return True, "접속돼요. 로그인 화면도 그대로예요."
