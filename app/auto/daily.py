"""Whether today's run is due, and the app's own clock for it.

The Windows Task Scheduler starts the run at the set time. This makes sure it
happened: while the app sits in the tray it looks twice a minute, and starts
the run itself when the time has passed and nothing came of it — the PC was
off, the scheduler is not allowed on this PC, or the first try broke on
something that passes (no network yet, thebell slow).

The run is always a separate process (`--auto`), whoever starts it. It can't
take the app down, and quitting the app does not stop it.
"""
from __future__ import annotations

import asyncio
import subprocess
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from app.auto import schedule, state
from app.config import settings
from app.services.business_day import is_business_day
from app.utils import autostart, procs
from app.utils.logging import get_logger

logger = get_logger(__name__)
KST = ZoneInfo("Asia/Seoul")

TICK_SECONDS = 30
FIRST_LOOK_SECONDS = 20
GRACE = timedelta(minutes=2)            # the Task Scheduler goes first
RETRY_AFTER = timedelta(minutes=15)
MAX_STARTS = 3                          # by the app itself, per day
SLOW_AFTER = timedelta(minutes=45)      # a run still going then deserves a word
# Later than this, today's news goes into tomorrow's clipping instead.
LATEST = timedelta(hours=8)

_WEEKDAYS = "월화수목금토일"


def due_at(day: datetime) -> datetime:
    """The set time on `day`."""
    try:
        t = datetime.strptime(settings.AUTO_RUN_TIME, "%H:%M")
    except ValueError:                  # edited by hand in .env
        t = datetime.strptime("10:10", "%H:%M")
    return day.astimezone(KST).replace(hour=t.hour, minute=t.minute, second=0, microsecond=0)


def wrong_time(now: datetime, grace: timedelta = timedelta()) -> str:
    """Why a clock should not start the run now, "" when it is time:
    off | holiday | armed (turned on after today's time) | waiting | late"""
    if not schedule.enabled():
        return "off"
    if not is_business_day(now):
        return "holiday"
    due = due_at(now)
    armed = schedule.armed_at()
    if armed and due <= armed:
        return "armed"
    if now < due + grace:
        return "waiting"
    return "late" if now > due + LATEST else ""


@dataclass(frozen=True)
class Decision:
    start: bool
    why: str        # what wrong_time() says, or running | done | failed | tried | busy | due


def decide(now: datetime, busy: bool = False) -> Decision:
    """Should the app start the run right now?"""
    not_now = wrong_time(now, GRACE)
    if not_now:
        return Decision(False, not_now)
    if state.RunLock().holder():
        return Decision(False, "running")
    today = now.date().isoformat()
    if _settled(today):
        return Decision(False, "done")
    last = state.read_status()
    if last.get("run_date") == today and last.get("status") == "failed":
        if not last.get("retry"):
            return Decision(False, "failed")
        if now < _when(last.get("finished"), now) + RETRY_AFTER:
            return Decision(False, "tried")
    n, at = state.starts(today)
    if n >= MAX_STARTS:
        return Decision(False, "failed")
    if at and now < at + RETRY_AFTER:
        return Decision(False, "tried")
    if busy:
        return Decision(False, "busy")
    return Decision(True, "due")


def _when(iso: str | None, default: datetime) -> datetime:
    try:
        return datetime.fromisoformat(iso or "")
    except ValueError:
        return default


def retry_at(now: datetime) -> datetime | None:
    """When the app will try today's failed run again by itself, if it will
    (and is there to do it)."""
    last, today = state.read_status(), now.date().isoformat()
    if not (schedule.enabled() and last.get("run_date") == today
            and last.get("status") == "failed" and last.get("retry")):
        return None
    n, at = state.starts(today)
    if n >= MAX_STARTS:
        return None
    when = max(_when(last.get("finished"), now), at or now - RETRY_AFTER) + RETRY_AFTER
    return when if when <= due_at(now) + LATEST else None


def _settled(today: str) -> bool:
    """Today's clipping is made (or waits for a person): no clock starts another."""
    last = state.read_status()
    return (state.load_state().get("last_success_date") == today
            or (last.get("run_date") == today and last.get("status") == "held"))


def next_run(now: datetime) -> datetime | None:
    """The next time the run is meant to start, holidays skipped."""
    if not schedule.enabled():
        return None
    armed = schedule.armed_at()
    for i in range(1 if _settled(now.date().isoformat()) else 0, 21):
        due = due_at(now + timedelta(days=i))
        if due > now and is_business_day(due) and not (armed and due <= armed):
            return due
    return None


# --- starting it --------------------------------------------------------------------
_child: subprocess.Popen | None = None      # the run this app started last
_child_facts: dict = {}


def start_run(*flags: str) -> subprocess.Popen:
    """Start the unattended run as a program of its own. Raises OSError."""
    global _child, _child_facts
    _child_facts = {"started": time.time(), "dry_run": "--dry-run" in flags}
    _child = procs.start(procs.self_command("--auto", *flags))
    logger.info(f"[자동] 실행 시작 | pid={_child.pid} | {' '.join(flags) or '바로'}")
    return _child


def running() -> dict | None:
    """The run going on now: under way, or started by this app a moment ago
    and with nothing to show yet."""
    now = state.progress()
    if _child is not None and _child.poll() is None:
        now = {"stage": "start", "label": "시작하는 중", "detail": "", "percent": 0,
               **_child_facts, **(now or {})}
    return now


def manual_job_running() -> bool:
    from app.main import sessions
    from app.tray import ACTIVE
    return any(s.status.value in ACTIVE for s in list(sessions.values()))


def tick(now: datetime | None = None) -> Decision:
    now = now or datetime.now(KST)
    decision = decide(now, busy=manual_job_running())
    if decision.start:
        state.count_start(now)          # before starting: a start that dies at once counts too
        start_run("--scheduled")
    return decision


def make_sure(now: datetime | None = None) -> tuple[int, bool]:
    """--auto-check --scheduled, started by the Task Scheduler 50 minutes after
    the set time: run now if nothing has, or speak up if the day went wrong.
    Returns (exit code, whether there was anything to do)."""
    from app.auto import runner

    now = now or datetime.now(KST)
    decision = decide(now)
    if decision.start:
        state.count_start(now)
        result = asyncio.run(runner.run(runner.RunOptions(scheduled=True, now=now)))
        return result.exit_code, result.status != "skipped"
    if decision.why == "running":
        # After a late sign-in Windows makes up for both tasks at once: a run
        # that has only just begun is not a problem.
        began = float((state.RunLock().holder() or {}).get("started", 0))
        if now.timestamp() - began < SLOW_AFTER.total_seconds():
            return 0, False
    if decision.why in ("running", "failed"):
        return (0 if runner.check(now)[0] else 1), True
    return 0, False


async def watch() -> None:
    """For as long as the app runs (started by app/main.py)."""
    await asyncio.sleep(FIRST_LOOK_SECONDS)
    for what, repair in (("시작 프로그램", autostart.refresh), ("작업 스케줄러", schedule.sync)):
        try:
            await asyncio.to_thread(repair)
        except Exception as e:
            logger.warning(f"[예약] {what} 확인 실패 | {type(e).__name__}: {e}")
    while True:
        try:
            await asyncio.to_thread(tick)
        except Exception as e:
            logger.warning(f"[예약] 자동 실행 확인 실패 | {type(e).__name__}: {e}")
        await asyncio.sleep(TICK_SECONDS)


# --- in words, for the pages and the tray ----------------------------------------------
def day_words(when: datetime, now: datetime) -> str:
    """오늘 10:10 · 내일(목) 10:10 · 12월 28일(월) 10:10"""
    days = (when.date() - now.date()).days
    weekday = _WEEKDAYS[when.weekday()]
    day = {0: "오늘", 1: f"내일({weekday})", -1: "어제"}.get(days, f"{when.month}월 {when.day}일({weekday})")
    return f"{day} {when:%H:%M}"


_OUTCOMES = {"delivered": "전달까지 끝났어요", "held": "검수를 기다리고 있어요",
             "failed": "끝내지 못했어요", "skipped": "건너뛰었어요"}
_TRIAL_OUTCOMES = {"dry_run": "처음부터 끝까지 잘 됐어요", "held": "실제였다면 여기서 검수를 기다려요",
                   "failed": "끝내지 못했어요", "skipped": "건너뛰었어요"}


def blockers() -> list[dict]:
    """What would stop an unattended run however often it is tried: things a
    person can leave out while clipping by hand."""
    out = []
    if not settings.ANTHROPIC_API_KEY:
        out.append({"text": "Claude API 키가 없어요", "href": "/setup#step-1"})
    if not settings.has_thebell_credentials:
        what = "비밀번호가" if settings.THEBELL_ID else "아이디와 비밀번호가"
        out.append({"text": f"더벨 {what} 저장돼 있지 않아요", "href": "/setup#step-2"})
    return out


def overview(now: datetime | None = None) -> dict:
    """Everything the home page, the settings page and the tray say about the
    daily run. Reads files only, so it is cheap to ask often."""
    now = now or datetime.now(KST)
    on = schedule.enabled()
    today = now.date().isoformat()
    last = state.read_status()
    going = running()
    coming = next_run(now)
    again = retry_at(now)

    if going:
        today_is = "running"
    elif last.get("run_date") == today and last.get("status") in ("delivered", "held", "failed"):
        today_is = {"delivered": "done", "held": "held"}.get(last["status"], "failed")
    elif state.load_state().get("last_success_date") == today:
        today_is = "done"
    elif not on:
        today_is = "off"
    else:
        why = decide(now, busy=manual_job_running()).why
        today_is = {"late": "missed", "due": "due", "tried": "due", "failed": "failed", "busy": "busy",
                    "holiday": "holiday", "armed": "armed"}.get(why, "waiting")

    result = {
        "available": schedule.available(),
        "enabled": on,
        "time": settings.AUTO_RUN_TIME,
        "by_app": on and bool(schedule.info().get("error")),
        "error": schedule.info().get("error", "") if on else "",
        "today": today_is,
        "next": {"at": coming.isoformat(), "text": day_words(coming, now)} if coming else None,
        "running": None, "last": None,
        "blockers": blockers(), "trial": None,
    }
    if going:
        began = datetime.fromtimestamp(going["started"], KST)
        result["running"] = {
            "label": going["label"], "detail": going["detail"], "percent": going["percent"],
            "started": began.isoformat(), "minutes": max(0, int((now - began).total_seconds() // 60)),
            "trial": bool(going.get("dry_run"))}
    if last:
        result["last"] = {**_outcome(last, now), "retry": f"{again:%H:%M}" if again else ""}
    trial = state.read_trial()
    if trial:
        result["trial"] = _outcome(trial, now, _TRIAL_OUTCOMES)
    result["card"] = _card(result)
    return result


def _card(v: dict) -> dict | None:
    """The home page's card: how the daily run stands and what one can do now.
    acts: {do: run | pdf | folder, label, ask?} or {href, label}."""
    if not (v["available"] or v["running"] or v["last"]):
        return None
    last, coming = v["last"] or {}, (v["next"] or {}).get("text", "")
    then = f"다음 자동 클리핑은 {coming}이에요." if coming else ""
    files = ([{"do": "pdf", "label": "PDF 열기"}, {"do": "folder", "label": "폴더 열기"}]
             if last.get("has_files") else [])

    def card(tone: str, title: str, text: str = "", *acts: dict, **more) -> dict:
        return {"tone": tone, "title": title, "text": text, "acts": list(acts), **more}

    def run(label: str, ask: str = "") -> dict:
        return {"do": "run", "label": label, "ask": ask}

    today, going = v["today"], v["running"]
    if going:
        return card("busy", "시험 실행을 하고 있어요" if going["trial"] else "자동 클리핑을 하고 있어요",
                    going["label"], detail=going["detail"], percent=going["percent"], minutes=going["minutes"])
    if today == "done":
        return card("ok", "오늘 자동 클리핑을 마쳤어요", f"{last.get('when', '')} · {last.get('text', '')}. {then}".strip(),
                    *files, run("다시 만들기", "오늘 클리핑은 이미 끝났어요.\n처음부터 다시 만들까요? AI 비용이 한 번 더 들어요."))
    if today == "held":
        return card("warn", "오늘 자동 클리핑을 확인해 주세요", (last.get("reasons") or ["검수를 기다리고 있어요"])[0], *files)
    if not v["enabled"] and today != "failed":
        return card("idle", "매일 자동 클리핑이 꺼져 있어요",
                    f"켜 두면 평일 {v['time']}에 알아서 모으고 정리해 둬요.",
                    {"href": "/setup#step-6", "label": "켜러 가기"})
    if v["blockers"]:
        return card("err" if today == "failed" else "warn", "자동 클리핑에 필요한 설정이 빠졌어요",
                    " · ".join(b["text"] for b in v["blockers"]),
                    {"href": v["blockers"][0]["href"], "label": "채우러 가기"})
    if today == "failed":
        why = (last.get("reasons") or ["이유를 알 수 없어요"])[0]
        return card("err", "오늘 자동 클리핑을 끝내지 못했어요",
                    why + (f" — {last['retry']}쯤 다시 해볼게요." if last.get("retry") else ""), run("지금 다시 실행"))
    if today == "missed":
        return card("warn", "오늘 자동 클리핑을 놓쳤어요",
                    f"그 시각에 PC가 꺼져 있었나 봐요. {then} 오늘 기사도 함께 담아요.", run("지금 실행"))
    if today == "busy":
        return card("idle", "자동 클리핑이 차례를 기다려요", "지금 하는 클리핑이 끝나면 시작할게요.")
    if today == "due":
        return card("busy", "자동 클리핑을 곧 시작해요", "")
    before = [{"do": "pdf", "label": "지난 PDF"}] if last.get("status") == "delivered" and files else []
    if today == "holiday":
        return card("idle", "오늘은 쉬는 날이에요", then, *before,
                    run("그래도 실행", "오늘은 영업일이 아니에요. 그래도 지금 클리핑할까요?"))
    return card("idle", f"{coming}에 자동으로 클리핑해요" if coming else "매일 자동 클리핑이 켜져 있어요",
                f"지난 실행은 {last['when']}, {last['text']}." if last.get("when") else "PC만 켜 두면 알아서 해요.",
                *before, run("지금 실행", "지금 바로 시작할까요?\n끝나면 오늘 자동 실행은 건너뛰어요."
                             if today == "waiting" else ""))


def _outcome(st: dict, now: datetime, words: dict = _OUTCOMES) -> dict:
    finished, status = _when(st.get("finished"), now), st.get("status", "")
    text = words.get(status, status)
    count = (st.get("counts") or {}).get("fetched")
    if status in ("delivered", "dry_run") and count:
        text += f" · 기사 {count}건"
    return {"status": status, "at": finished.isoformat(), "when": day_words(finished, now),
            "text": text, "reasons": st.get("reasons") or [], "warnings": st.get("warnings") or [],
            "has_files": bool(result_files(st))}


def result_files(last: dict | None = None) -> dict:
    """{"pdf" | "docx" | "zip": path} of the last run, those that still exist."""
    last = last if last is not None else state.read_status()
    folder = last.get("archive")
    paths = [Path(folder) / name for name in last.get("files") or []] if folder else []
    return {p.suffix.lstrip(".").lower(): p for p in paths if p.is_file()}
