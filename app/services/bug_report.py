"""Bug reports: a mail the user writes to the maintainer, with diagnostics.

Nothing is sent from here. The page opens the user's own mail program with
the address, subject and body filled in (mailto:), or — on Windows — an
Outlook draft with the diagnostics file attached (.eml marked X-Unsent, which
Outlook opens as a message still being written). The user sees everything
that goes into it first, and keys, passwords, the device key and mail
addresses are masked out of all of it.
"""
from __future__ import annotations

import platform
import re
import subprocess
import sys
from datetime import datetime, timedelta
from email.message import EmailMessage
from functools import lru_cache
from pathlib import Path

from app.config import settings
from app.services import claude_models
from app.utils.logging import get_logger
from app.utils.paths import app_dir, is_frozen
from app.version import VERSION

logger = get_logger(__name__)

# The maintainer's work address, kept in two parts so address harvesters
# reading the public repository don't pick it up whole. BUG_REPORT_TO in .env
# sends reports elsewhere.
_MAINTAINER = ("wankyukim", "uamco.co.kr")

SUBJECT_PREFIX = "[News Clipper 버그]"
WHERE = ("수집(크롤링)", "AI 추천", "분류·목차", "보고서(PDF·Word)", "자동 실행", "로그인·기기 인증",
         "설정·환경 점검", "기타")
PROBLEM_LINES = 30          # warnings and errors listed in the report
LOG_TAIL_LINES = 300        # last lines of the log in the attached file
LOG_DAYS = 2


def recipient() -> str:
    return (settings.BUG_REPORT_TO or "").strip() or "@".join(_MAINTAINER)


# --- masking -----------------------------------------------------------------

_PATTERNS = [
    (re.compile(r"sk-ant-[A-Za-z0-9_\-]{6,}"), "sk-ant-•••"),
    (re.compile(r"(?:%01|\x01)\d{21}C"), "•••(기기 인증키)"),
    (re.compile(r"(?<![0-9])\d{21}C(?![A-Za-z0-9])"), "•••(기기 인증키)"),
    (re.compile(r"(://)[^/\s:@]+:[^/\s@]+@"), r"\1•••@"),                     # user:pass@host
    (re.compile(r"(?i)\b(password|passwd|pw|token|secret|api[_-]?key)(\s*[=:]\s*)\S+"), r"\1\2•••"),
    (re.compile(r"\b([A-Za-z0-9._%+\-])[A-Za-z0-9._%+\-]*@([A-Za-z0-9.\-]+\.[A-Za-z]{2,})\b"), r"\1•••@\2"),
]


def _secrets() -> list[str]:
    from app.config import SECRET_FIELDS
    vals = [str(getattr(settings, name, "") or "") for name in (*SECRET_FIELDS, "THEBELL_ID")]
    try:
        from app.services import device_key
        if settings.THEBELL_DEVICE_KEY:
            vals += [device_key.served(settings.THEBELL_DEVICE_KEY),
                     device_key.key_of(settings.THEBELL_DEVICE_KEY)]
    except Exception:
        pass
    # Longest first, so a value that contains another is masked whole.
    return sorted({v.strip() for v in vals if v and len(v.strip()) >= 3}, key=len, reverse=True)


def redact(text: str) -> str:
    """The text with every secret this app knows of, and secret-looking values, masked."""
    for value in _secrets():
        text = text.replace(value, "•••")
    for pattern, repl in _PATTERNS:
        text = pattern.sub(repl, text)
    return text


# --- what goes into a report -------------------------------------------------------

@lru_cache(maxsize=1)
def version() -> str:
    if is_frozen():
        try:
            built = datetime.fromtimestamp(Path(sys.executable).stat().st_mtime)
            return f"{VERSION} · 실행 파일 · 빌드 {built:%Y-%m-%d %H:%M}"
        except OSError:
            return f"{VERSION} · 실행 파일"
    try:
        out = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=app_dir(),
                             capture_output=True, text=True, timeout=3,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        commit = out.stdout.strip()
        if out.returncode == 0 and commit:
            return f"{VERSION} · 소스 · 커밋 {commit}"
    except (OSError, subprocess.SubprocessError):
        pass
    return f"{VERSION} · 소스"


def _log_files() -> list[Path]:
    root = Path(settings.LOG_DIR)
    if not root.is_dir():
        return []
    since = (datetime.now() - timedelta(days=LOG_DAYS - 1)).strftime("%Y-%m-%d")
    return sorted((p for p in root.glob("*_*.log") if p.stem.rsplit("_", 1)[-1] >= since),
                  key=lambda p: (p.stem.rsplit("_", 1)[-1], p.name))


def _log_lines() -> list[str]:
    lines: list[str] = []
    for path in _log_files():
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        tag = path.stem.rsplit("_", 1)[0]
        lines += [f"{tag} {ln}" for ln in text.splitlines() if ln.strip()]
    return lines


_PROBLEM = re.compile(r"\[(W|E)\]")


def recent_problems(limit: int = PROBLEM_LINES) -> list[str]:
    return [redact(ln) for ln in _log_lines() if _PROBLEM.search(ln)][-limit:]


def _schedule_words() -> str:
    from app.auto import schedule
    if not schedule.enabled():
        return f"꺼짐 (시각 {settings.AUTO_RUN_TIME})"
    why = schedule.info().get("error")
    return f"평일 {settings.AUTO_RUN_TIME} · " + (f"앱이 직접 ({why})" if why else "작업 스케줄러")


def _app_lines() -> list[str]:
    model = claude_models.active()
    lines = [
        f"버전: {version()}",
        f"PC: {platform.platform()} · Python {platform.python_version()}",
        f"모델: {claude_models.name(model)} ({model}) · "
        f"새 버전 {'자동으로 바꾸기' if settings.CLAUDE_AUTO_UPDATE else '직접 바꾸기'}",
        "추천 기사 수: " + (f"약 {settings.AUTO_MAX_COUNT}건" if settings.AUTO_MAX_COUNT else "AI가 정하기"),
        f"자동 실행: {_schedule_words()} · 방식 {settings.AUTO_MODE}",
        f"더벨 계정: {'입력됨' if settings.THEBELL_ID else '없음 (브라우저에서 로그인)'}"
        f" · 기기 인증키: {'등록됨' if settings.THEBELL_DEVICE_KEY else '없음'}",
    ]
    try:
        from app.services import sections, taxonomy
        lines.append(f"목차 업종 {len(taxonomy.current().industries)}개 · "
                     f"더벨 분야 {len(sections.selected_codes())}개")
    except Exception:
        pass
    return lines


def _check_lines(limit: int | None = None) -> list[str]:
    try:
        from app.services import checkup
        rep = checkup.run()
    except Exception as e:
        return [f"환경 점검을 하지 못했어요 ({type(e).__name__})"]
    c = rep["counts"]
    lines = [f"{rep['verdict']} (문제 {c['error']} · 확인 {c['warn']} · 정상 {c['ok']})"]
    words = {"error": "문제", "warn": "확인"}
    rows = [ch for g in rep["groups"] for ch in g["checks"] if ch["status"] in words]
    for ch in rows[:limit]:
        lines.append(f"- [{words[ch['status']]}] {ch['label']}: {ch['detail']}")
    return lines


def _run_lines() -> list[str]:
    try:
        from app.auto import state
        s = state.read_status()
    except Exception:
        s = {}
    if not s:
        return ["기록 없음"]
    when = (s.get("finished") or s.get("run_date") or "")[:16].replace("T", " ")
    lines = [f"{when} · {s.get('status', '?')}"]
    lines += [f"- {x}" for x in (s.get("reasons") or [])[:5]]
    c = s.get("counts") or {}
    if c:
        lines.append("- " + " → ".join(f"{k} {v}" for k, v in c.items()))
    return lines


def diagnostics(full: bool = False) -> str:
    """What the report carries: short for a mail body, full for the attached file."""
    parts = [
        ("앱", _app_lines()),
        ("환경 점검", _check_lines(None if full else 6)),
        ("마지막 자동 실행", _run_lines()),
        ("최근 경고·오류", recent_problems(PROBLEM_LINES if full else 8) or ["없음"]),
    ]
    if full:
        parts.append((f"최근 로그 {LOG_TAIL_LINES}줄",
                      [redact(ln) for ln in _log_lines()[-LOG_TAIL_LINES:]] or ["없음"]))
    out = []
    for title, lines in parts:
        out += [f"[{title}]", *lines, ""]
    return redact("\n".join(out).strip())


# --- the mail ------------------------------------------------------------------------

def subject(summary: str) -> str:
    s = " ".join(summary.split())
    return f"{SUBJECT_PREFIX} {s[:60]}{'…' if len(s) > 60 else ''}".strip()


def body(summary: str, details: str = "", where: str = "", diag: str = "") -> str:
    lines = ["안녕하세요, News Clipper 사용 중 문제가 있어 알려 드려요.", "",
             f"■ 증상\n{summary.strip()}"]
    if where:
        lines += ["", f"■ 어디서\n{where}"]
    if details.strip():
        lines += ["", f"■ 자세한 상황 (재현 방법·화면 등)\n{details.strip()}"]
    if diag:
        lines += ["", "■ 진단 정보 (자동 생성 · 키와 비밀번호는 가렸어요)", diag]
    return "\n".join(lines) + "\n"


def eml(summary: str, details: str = "", where: str = "", with_diagnostics: bool = True) -> bytes:
    """An unsent message Outlook opens ready to edit, the full diagnostics attached."""
    msg = EmailMessage()
    msg["To"] = recipient()
    msg["Subject"] = subject(summary)
    msg["X-Unsent"] = "1"
    short = diagnostics() if with_diagnostics else ""
    msg.set_content(body(summary, details, where, short), charset="utf-8")
    if with_diagnostics:
        stamp = datetime.now().strftime("%Y%m%d-%H%M")
        msg.add_attachment(diagnostics(full=True).encode("utf-8"), maintype="text", subtype="plain",
                           filename=f"clipper-diagnostics-{stamp}.txt")
    return bytes(msg)


def open_draft(data: bytes) -> bool:
    """Write the draft and open it in the PC's mail program (Windows). False when
    nothing could open it, so the page can offer the file instead."""
    if sys.platform != "win32":
        return False
    folder = Path(settings.STATE_DIR) / "bug-reports"
    try:
        folder.mkdir(parents=True, exist_ok=True)
        for old in sorted(folder.glob("*.eml"))[:-5]:      # keep the last few only
            old.unlink(missing_ok=True)
        path = folder / f"bug-report-{datetime.now():%Y%m%d-%H%M%S}.eml"
        path.write_bytes(data)
        import os
        os.startfile(str(path))      # noqa: S606 - a file this app just wrote
        return True
    except OSError as e:
        logger.warning(f"[버그 신고] 메일 초안을 열지 못함 | {e}")
        return False
