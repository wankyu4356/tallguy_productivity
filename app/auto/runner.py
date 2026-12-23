"""The unattended clipping run: crawl → pick → fetch → classify → build → deliver.

No web page and no person. Every stage saves a checkpoint, every stage is
checked (app/auto/gates.py), and the run ends in exactly one of:

  delivered  every check passed; files copied and people told
  held       something needs a human eye; the draft waits in the app
  failed     could not produce a draft (login, site down…); people told
  skipped    not a business day / already done / another run in progress
"""
from __future__ import annotations

import asyncio
import json
import os
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from pydantic import BaseModel

from app.auto import deliver as deliver_mod
from app.auto import gates as G
from app.auto import notify, preflight, state
from app.config import settings
from app.models.schemas import (ArticleInfo, ArticleRecommendation, ArticleWithContent,
                                ClassifiedOutput, SessionState, SessionStatus)
from app.services import claude_models, llm_usage
from app.services.business_day import CLIPPING_HOUR, get_clipping_window, is_business_day
from app.services.outputs import BASENAME, Outputs, build_outputs, date_label
from app.utils.logging import get_logger, setup_logging

KST = ZoneInfo("Asia/Seoul")
logger = get_logger(__name__)

STAGES = ["new", "crawl", "recommend", "fetch", "classify", "build", "done"]
LOGIN_RETRY_WAIT = 30.0
CRAWL_RETRY_WAIT = 30.0
EXIT_CODES = {"delivered": 0, "skipped": 0, "dry_run": 0, "held": 2, "failed": 1}


class LoginFailed(Exception):
    pass


@dataclass
class RunOptions:
    force: bool = False            # run on a non-business day / redo a finished day
    dry_run: bool = False          # build everything, deliver and notify nothing
    resume: bool = True            # continue from today's checkpoint if there is one
    mode: str | None = None        # override AUTO_MODE
    date_from: datetime | None = None
    date_to: datetime | None = None
    now: datetime | None = None
    # Started by a clock (the Task Scheduler or the app's own, daily.py) rather
    # than a person: only when the time has come, and patient about the network.
    scheduled: bool = False


@dataclass
class RunResult:
    status: str
    reasons: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    report: dict = field(default_factory=dict)

    @property
    def exit_code(self) -> int:
        return EXIT_CODES.get(self.status, 1)


class Checkpoint(BaseModel):
    date_from: datetime
    date_to: datetime
    stage: str = "new"
    articles: list[ArticleInfo] = []
    crawl_report: dict = {}
    recommendations: list[ArticleRecommendation] = []
    selected_ids: list[str] = []
    fetched: list[ArticleWithContent] = []
    fetch_report: dict = {}
    classification: ClassifiedOutput | None = None
    login: dict = {}

    def reached(self, stage: str) -> bool:
        return STAGES.index(self.stage) >= STAGES.index(stage)

    def save(self, run_dir: Path, stage: str | None = None) -> None:
        if stage:
            self.stage = stage
        run_dir.mkdir(parents=True, exist_ok=True)
        tmp = run_dir / "checkpoint.json.tmp"
        tmp.write_text(self.model_dump_json(indent=1), encoding="utf-8")
        tmp.replace(run_dir / "checkpoint.json")

    @classmethod
    def load(cls, run_dir: Path, date_from: datetime, date_to: datetime,
             open_end: bool = False) -> "Checkpoint | None":
        """Today's checkpoint, if it is for the same window. `open_end`: this
        window ends now, so one that ended a little earlier will do."""
        try:
            ck = cls.model_validate_json((run_dir / "checkpoint.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        same_end = ck.date_to == date_to or (open_end and ck.date_to < date_to)
        if ck.date_from != date_from or not same_end:
            return None
        # Only keep fetched articles whose PDF is still on disk.
        ck.fetched = [f for f in ck.fetched if f.pdf_path and Path(f.pdf_path).exists()]
        return ck


def compute_window(now: datetime, last_end: datetime | None) -> tuple[datetime, datetime, str]:
    """(from, to, note). Normally the standard window; after missed days it
    starts where the last delivered clipping ended, so nothing falls in a gap.

    A run set for before 10:00 ends when it starts: news from then until 10:00
    does not exist yet, and belongs to the next one."""
    date_from, date_to = get_clipping_window(now)
    date_to = min(date_to, now.replace(second=0, microsecond=0))
    note = ""
    if last_end and last_end < date_from and last_end.date() == date_from.date():
        date_from = last_end            # yesterday's run ended early too: the usual case
    elif last_end and last_end < date_from:
        limit = date_to - timedelta(days=settings.AUTO_MAX_LOOKBACK_DAYS)
        if last_end >= limit:
            note = f"이전 실행 공백을 포함해 {last_end:%m-%d %H:%M}부터 수집합니다"
            date_from = last_end
        else:
            note = (f"마지막 전달({last_end:%Y-%m-%d}) 이후 공백이 {settings.AUTO_MAX_LOOKBACK_DAYS}일을 "
                    f"넘어 {limit:%m-%d %H:%M}부터만 수집합니다")
            date_from = limit
    return date_from, date_to, note


def _say(msg: str) -> None:
    logger.info(f"[자동] {msg}")
    _progress.detail(msg)


# --- how far it is, for the app to show -------------------------------------------------
class _Progress:
    """Writes state/progress.json, which the tray and the pages of the running
    app read: the run itself is another process and has no page of its own."""

    # stage: (what it is called, where it starts and ends on the bar)
    STAGES = {"start": ("준비하는 중", 0, 2), "network": ("인터넷 연결을 기다리는 중", 0, 2),
              "login": ("더벨에 로그인하는 중", 2, 6), "crawl": ("기사 목록을 모으는 중", 6, 45),
              "recommend": ("AI가 기사를 고르는 중", 45, 55), "fetch": ("기사 본문을 받는 중", 55, 85),
              "classify": ("AI가 목차를 짜는 중", 85, 93), "build": ("PDF와 목차를 만드는 중", 93, 98),
              "deliver": ("파일을 전달하는 중", 98, 100)}
    EVERY = 0.4

    def __init__(self):
        self.info: dict = {}
        self.on = False
        self._written = 0.0
        self._done = self._total = 0

    def begin(self, dry_run: bool) -> None:
        self.on = True
        self.info = {"pid": os.getpid(), "dry_run": dry_run}
        self.stage("start")

    def end(self) -> None:
        if self.on:
            self.on = False
            state.clear_progress()

    def stage(self, name: str, total: int = 0) -> None:
        label, low, _ = self.STAGES[name]
        self._done, self._total = 0, total
        self.info.update(stage=name, label=label, detail="", percent=low)
        self._write(force=True)

    def detail(self, text: str) -> None:
        self.info["detail"] = text[:120]
        self._write()

    def step(self, done: int, total: int | None = None) -> None:
        self._done, self._total = done, total or self._total
        _, low, high = self.STAGES[self.info.get("stage", "start")]
        if self._total:
            self.info["percent"] = round(low + (high - low) * min(done / self._total, 1))
        self._write()

    def next(self) -> None:
        self.step(self._done + 1)

    def on_crawl(self, msg: str) -> None:
        if msg.startswith("카테고리 수집 시작:"):
            self.detail(msg.split(":", 1)[1].strip())
        elif "수집 완료" in msg or msg.startswith("⚠ '"):
            self.next()
        elif msg.startswith("기사 상세정보 보완"):
            self.detail("날짜와 요약 확인")

    def _write(self, force: bool = False) -> None:
        if self.on and (force or time.time() - self._written >= self.EVERY):
            self._written = time.time()
            state.write_progress(self.info)


_progress = _Progress()


# --- stage adapters (tests replace these) -------------------------------------------
class Browser:
    """One Edge window and one login for the whole run, opened when first needed."""

    def __init__(self):
        self.bm = None
        self.ctx = None
        self.login: dict = {}

    async def ensure(self) -> None:
        if self.ctx is not None:
            return
        from app.services import crawler
        from app.services.browser import BrowserManager, kill_orphans

        profile = Path(settings.AUTO_PROFILE_DIR)
        await asyncio.to_thread(kill_orphans, profile)
        if self.bm is None:
            self.bm = BrowserManager()
            await self.bm.start()
        for attempt in (1, 2):
            self.ctx = await self.bm.new_context(headless=settings.AUTO_HEADLESS,
                                                 profile_dir=profile)
            ok = await crawler.login(self.ctx, on_progress=_say, unattended=True)
            self.login = dict(crawler.last_login)
            if ok:
                return
            await self.close()
            # thebell said no to the account itself: asking again only risks a lock.
            if self.login.get("final") or attempt == 2:
                raise LoginFailed(self.login.get("notice") or "더벨 자동 로그인에 실패했습니다")
            logger.warning(f"[자동] 로그인 실패 — {LOGIN_RETRY_WAIT:.0f}초 뒤 한 번 더 시도")
            await asyncio.sleep(LOGIN_RETRY_WAIT)

    async def close(self) -> None:
        if self.ctx is not None:
            try:
                await self.ctx.close()
            except Exception as e:
                logger.debug(f"브라우저 종료 중 오류: {e}")
            self.ctx = None

    def relogin(self, driver) -> bool:
        from app.services import crawler
        ok = crawler.relogin_sync(driver, _say, True)
        self.login = dict(crawler.last_login)
        return ok


async def _do_crawl(browser: Browser, date_from: datetime, date_to: datetime, report: dict):
    from app.services import sections
    from app.services.crawler import crawl_all_categories
    plan = sections.plan()
    _progress.stage("crawl", total=len(plan))
    return await crawl_all_categories(browser.ctx, date_from, date_to, _progress.on_crawl, report,
                                      plan=plan, relogin=browser.relogin)


async def _do_recommend(articles: list[ArticleInfo]):
    from app.services.llm_classifier import recommend_articles
    await claude_models.check()         # at most once a day, wherever it happens
    return await recommend_articles(articles, max_count=settings.AUTO_MAX_COUNT or None,
                                    use_batch=True)


async def _do_fetch(browser: Browser, articles: list[ArticleInfo], pdf_dir: Path, report: dict):
    from app.services.article_fetcher import fetch_articles
    _progress.stage("fetch", total=len(articles))

    def on_step(number: int, total: int, title: str = "") -> None:
        _progress.step(number - 1, total)
        _progress.detail(title)
    return await fetch_articles(browser.ctx, articles, pdf_dir, None, on_step=on_step,
                                relogin=browser.relogin, report=report)


async def _do_classify(articles: list[ArticleWithContent]):
    from app.services.llm_classifier import classify_articles
    return await classify_articles(articles)


# --- the run ---------------------------------------------------------------------------
class _Run:
    def __init__(self, opts: RunOptions, now: datetime):
        self.opts, self.now = opts, now
        self.mode = (opts.mode or settings.AUTO_MODE or "full").lower()
        self.gates: list[G.Gate] = []
        self.notes: list[str] = []
        self.timings: dict[str, float] = {}
        self.usage = llm_usage.start_run(settings.LLM_TOKEN_BUDGET)
        self.ck: Checkpoint | None = None
        self.run_dir: Path | None = None
        self.run_date = now.date().isoformat()
        self.outputs: Outputs | None = None
        self.delivered_to: Path | None = None
        self.browser = Browser()
        self.started = time.time()

    def clock(self) -> datetime:
        """The time now, counted from the time the run was given."""
        return self.now + timedelta(seconds=time.time() - self.started)

    def add(self, gates: list[G.Gate]) -> list[G.Gate]:
        for g in gates:
            (logger.info if g.ok else logger.warning)(
                f"[자동:검사] {'통과' if g.ok else '미통과'} | {g.name} | {g.detail}")
        self.gates += gates
        return G.failed(gates, True)

    def blocking(self) -> list[str]:
        return [f"{g.name}: {g.detail}" for g in G.failed(self.gates, True)]

    def warnings(self) -> list[str]:
        return self.notes + [f"{g.name}: {g.detail}" for g in G.failed(self.gates, False)]

    async def timed(self, name: str, coro):
        t = time.time()
        try:
            return await coro
        finally:
            self.timings[name] = round(self.timings.get(name, 0) + time.time() - t, 1)


# The Task Scheduler makes up for a missed start as soon as it can, which may
# be the next morning before that day's own time, or on a holiday.
_NOT_NOW = {"off": "자동 실행이 꺼져 있습니다", "holiday": "영업일이 아닙니다",
            "armed": "오늘 시각이 지난 뒤에 켜서 다음 영업일부터 실행합니다",
            "waiting": "오늘 실행 시각 전입니다",
            "late": "너무 늦어 오늘 기사는 다음 클리핑에 함께 담습니다"}


async def run(opts: RunOptions | None = None) -> RunResult:
    opts = opts or RunOptions()
    setup_logging(settings.LOG_LEVEL, log_dir=settings.LOG_DIR,
                  keep_days=settings.LOG_KEEP_DAYS, name="auto")
    now = opts.now or datetime.now(KST)
    if opts.scheduled:
        from app.auto import daily
        why = daily.wrong_time(now, grace=timedelta(minutes=-1))
        if why:
            # Nothing is recorded: that is about the clock, not about a run.
            logger.info(f"[자동] 시작하지 않음 — {_NOT_NOW[why]}")
            return RunResult("skipped", [_NOT_NOW[why]])
    lock = state.RunLock()
    if not lock.acquire():
        logger.warning("[자동] 다른 자동 실행이 진행 중이라 종료합니다")
        return RunResult("skipped", ["다른 자동 실행이 진행 중입니다"])
    run_ = _Run(opts, now)
    try:
        return await _pipeline(run_)
    except LoginFailed as e:
        # Refused by thebell itself (wrong password, too many PCs): asking
        # again by itself could lock the account.
        return _finish(run_, "failed", [f"더벨 로그인 실패 — {e}"],
                       retry=not run_.browser.login.get("final"))
    except llm_usage.TokenBudgetExceeded as e:
        if run_.ck and run_.ck.articles:
            return _hold(run_, "select", [f"{e} — AI 단계를 멈췄습니다"])
        return _finish(run_, "failed", [str(e)])
    except Exception as e:
        logger.error(f"[자동] 예기치 못한 오류 | {type(e).__name__}: {e}", exc_info=True)
        return _finish(run_, "failed", [f"예기치 못한 오류 — {type(e).__name__}: {str(e)[:200]}"], retry=True)
    finally:
        await run_.browser.close()
        _progress.end()
        lock.release()


async def _pipeline(r: _Run) -> RunResult:
    opts, now = r.opts, r.now
    if not opts.force and not opts.date_from and not is_business_day(now):
        return _finish(r, "skipped", ["영업일이 아닙니다"], tell=False)

    date_from, date_to, note = compute_window(now, state.last_window_end())
    chosen = bool(opts.date_from and opts.date_to)
    if chosen:
        date_from, date_to, note = opts.date_from, opts.date_to, ""
    if note:
        r.notes.append(note)
    r.run_date = date_to.date().isoformat()
    # A trial looks at nothing and changes nothing of what the real runs left.
    once = not opts.force and not opts.dry_run
    if once and not chosen and state.load_state().get("last_success_date") == r.run_date:
        return _finish(r, "skipped", ["오늘 클리핑은 이미 전달했습니다"], tell=False)
    # A trial keeps to itself: it must not replace the files of a finished day.
    r.run_dir = Path(settings.ARCHIVE_DIR) / (f"{r.run_date} 시험" if opts.dry_run else r.run_date)
    logger.info(f"[자동] ===== 무인 실행 시작 | {date_from:%Y-%m-%d %H:%M} ~ {date_to:%Y-%m-%d %H:%M} "
                f"| 모드={r.mode} =====")

    pending = state.load_pending()
    if pending and once:
        if pending[1].get("run_date") == r.run_date:
            return _finish(r, "skipped", ["오늘 실행분이 검수 대기 중입니다"], tell=False)
        # An older draft nobody confirmed: this run's window starts at the last
        # delivered clipping, so it covers that period again.
        r.notes.append(f"확정되지 않은 {pending[1].get('run_date')} 검수 건을 이번 실행으로 대체했습니다")
        state.clear_pending()

    ck = None
    if opts.resume:
        ck = Checkpoint.load(r.run_dir, date_from, date_to,
                             open_end=not chosen and date_to.hour < CLIPPING_HOUR)
    if ck and ck.stage == "build" and opts.dry_run:
        ck = None                       # that trial is over; a new one tries everything
    if ck:
        date_to = ck.date_to
    if ck and ck.stage == "done" and once:
        r.ck = ck
        return _finish(r, "skipped", ["오늘 클리핑은 이미 전달했습니다"], tell=False)
    if ck and ck.stage != "new":
        logger.info(f"[자동] 체크포인트에서 이어서 진행 | 완료 단계={ck.stage}")
    r.ck = ck = ck if (ck and ck.stage != "done") else Checkpoint(date_from=date_from, date_to=date_to)

    _progress.begin(opts.dry_run)
    if opts.scheduled and settings.ANTHROPIC_API_KEY and settings.has_thebell_credentials:
        _progress.stage("network")          # without those, waiting would not help
        await asyncio.to_thread(preflight.wait_for_network)
    stopped = r.add(preflight.run())
    if stopped:
        return _finish(r, "failed", r.blocking(), retry=all(g.passing for g in stopped))

    # 1. crawl
    if not ck.reached("crawl"):
        _progress.stage("login")
        await r.timed("login", r.browser.ensure())
        ck.login = r.browser.login
        articles, report = await r.timed("crawl", _crawl_with_retry(r, date_from, date_to))
        seen = state.ledger_seen(exclude_run=r.run_date)
        fresh = [a for a in articles if a.id not in seen]
        if len(fresh) != len(articles):
            logger.info(f"[자동] 이전 클리핑에 이미 실린 기사 {len(articles) - len(fresh)}건 제외")
        ck.articles, ck.crawl_report = fresh, report
        if fresh:
            ck.save(r.run_dir, "crawl")
    r.add(G.crawl_gates(ck.articles, ck.crawl_report))
    if not ck.articles:
        return _finish(r, "failed", r.blocking() or ["수집된 기사가 없습니다"], retry=True)

    # 2. pick
    if not ck.reached("recommend"):
        _progress.stage("recommend")
        ck.recommendations = await r.timed("recommend", _do_recommend(ck.articles))
        ck.selected_ids = [x.article_id for x in ck.recommendations if x.recommended and not x.failed]
        ck.save(r.run_dir, "recommend")
    if r.add(G.recommend_gates(ck.recommendations, ck.selected_ids)):
        return _hold(r, "select", r.blocking())

    # 3. fetch
    selected = [a for a in ck.articles if a.id in set(ck.selected_ids)]
    if not ck.reached("fetch"):
        await r.timed("fetch", _fetch_all(r, selected))
        ck.save(r.run_dir, "fetch")
    await r.browser.close()
    if ck.login:
        r.add(G.login_gates(ck.login))
    r.add(G.fetch_gates(selected, ck.fetched, ck.fetch_report))
    if not ck.fetched:
        return _hold(r, "select", r.blocking() or ["기사 본문을 하나도 가져오지 못했습니다"])

    # 4. classify
    if not ck.reached("classify"):
        _progress.stage("classify")
        ck.classification = await r.timed("classify", _do_classify(ck.fetched))
        ck.save(r.run_dir, "classify")
    r.add(G.classify_gates(ck.classification))
    r.add(G.budget_gates(r.usage.summary()))

    if r.blocking():
        return _hold(r, "index", r.blocking())
    if r.mode == "approve":
        return _hold(r, "index", ["승인 모드 — 사람이 확인한 뒤 전달합니다"])

    # 5. build
    _progress.stage("build")
    t = time.time()
    r.outputs = await asyncio.to_thread(
        build_outputs, r.run_dir, ck.classification, ck.fetched, date_label(date_to))
    r.timings["build"] = round(time.time() - t, 1)
    if r.add(G.output_gates(r.outputs.pdf, r.outputs.zip, len(ck.fetched))):
        return _hold(r, "index", r.blocking())
    ck.save(r.run_dir, "build")
    if opts.dry_run:
        return _finish(r, "dry_run", ["시험 실행 — 전달과 알림은 하지 않았습니다"], tell=False)

    # 6. deliver
    _progress.stage("deliver")
    try:
        r.delivered_to = await asyncio.to_thread(
            deliver_mod.deliver, r.outputs.files(), r.run_date)
    except OSError as e:
        return _finish(r, "held", [f"{e} — 결과물은 보관 폴더에 있습니다: {r.run_dir}"])
    _mark_delivered(r.run_date, date_to, [f.info.id for f in ck.fetched])
    ck.save(r.run_dir, "done")
    return _finish(r, "delivered", [])


async def _crawl_with_retry(r: _Run, date_from: datetime, date_to: datetime):
    """A section that fails to load is usually a blip: try the crawl once more
    and keep whichever attempt lost fewer sections."""
    report: dict = {}
    articles = await _do_crawl(r.browser, date_from, date_to, report)
    if articles and not report.get("failed") and not report.get("crashed"):
        return articles, report
    logger.warning(f"[자동] 수집이 불완전합니다 (기사 {len(articles)}건, 실패 섹션 "
                   f"{report.get('failed')}) — {CRAWL_RETRY_WAIT:.0f}초 뒤 다시 수집")
    await asyncio.sleep(CRAWL_RETRY_WAIT)
    if report.get("browser_lost"):
        # The browser went away for good: the retry needs a new one. If that
        # cannot log in, the first attempt's articles are still the answer.
        logger.warning("[자동] 브라우저가 종료되어 새로 열고 다시 수집합니다")
        await r.browser.close()
        try:
            await r.browser.ensure()
        except Exception as e:
            logger.error(f"[자동] 브라우저를 다시 열지 못해 첫 수집 결과로 진행 | {e}")
            return articles, report
    report2: dict = {}
    articles2 = await _do_crawl(r.browser, date_from, date_to, report2)
    first = (len(report.get("failed") or []), -len(articles))
    second = (len(report2.get("failed") or []), -len(articles2))
    return (articles2, report2) if second <= first else (articles, report)


async def _fetch_all(r: _Run, selected: list[ArticleInfo]) -> None:
    ck = r.ck
    have = {f.info.id for f in ck.fetched}
    todo = [a for a in selected if a.id not in have]
    pdf_dir = r.run_dir / "individual"
    report: dict = {"failed": [], "relogins": 0}
    if todo:
        await r.browser.ensure()
        ck.login = ck.login or r.browser.login
        got = list(await _do_fetch(r.browser, todo, pdf_dir, report))
        if report.get("session_died"):
            # The browser itself went away. One fresh window, then the rest.
            logger.warning("[자동] 브라우저가 종료되어 새로 열고 남은 기사를 이어서 받습니다")
            await r.browser.close()
            await r.browser.ensure()
            done = {g.info.id for g in got}
            report2: dict = {}
            got += list(await _do_fetch(r.browser, [a for a in todo if a.id not in done],
                                        pdf_dir, report2))
            report = {"failed": report2.get("failed", []),
                      "relogins": report.get("relogins", 0) + report2.get("relogins", 0),
                      "session_died": bool(report2.get("session_died")), "restarted": True}
        ck.fetched += got
    order = {a.id: n for n, a in enumerate(selected)}
    ck.fetched = sorted((f for f in ck.fetched if f.info.id in order),
                        key=lambda f: order[f.info.id])
    ck.fetch_report = report


def _mark_delivered(run_date: str, date_to: datetime, article_ids: list[str]) -> None:
    state.save_state(last_window_end=date_to.isoformat(), last_success_date=run_date)
    state.ledger_add(run_date, article_ids)
    state.clear_pending()
    deliver_mod.prune_archive()


def _hold(r: _Run, at: str, reasons: list[str]) -> RunResult:
    """Park the draft where the app will show it for review.

    at="select": the person chooses the articles (nothing fetched yet).
    at="index":  the person checks the table of contents, then the app builds
                 and delivers.
    """
    ck = r.ck
    session = SessionState(
        session_id=str(uuid.uuid4()),
        status=SessionStatus.REVIEW_READY if at == "index" else SessionStatus.RECOMMEND_DONE,
        articles=ck.articles, recommendations=ck.recommendations,
        selected_ids=ck.selected_ids if at == "index" else [],
        articles_with_content=ck.fetched if at == "index" else [],
        classification=ck.classification if at == "index" else None,
        date_from=ck.date_from, date_to=ck.date_to,
        origin="auto", output_dir=str(r.run_dir), run_date=r.run_date,
        progress_messages=["자동 실행 결과를 검수해 주세요: " + " / ".join(reasons)],
    )
    if not r.opts.dry_run:
        state.save_pending(session, {"run_date": r.run_date, "at": at, "reasons": reasons,
                                     "created": datetime.now(KST).isoformat()})
    return _finish(r, "held", reasons)


def _report(r: _Run, status: str, reasons: list[str], retry: bool = False) -> dict:
    ck = r.ck
    return {
        "status": status,
        "retry": retry,
        "run_date": r.run_date,
        "mode": r.mode,
        "started": r.now.isoformat(),
        "finished": r.clock().isoformat(),
        "elapsed_seconds": round(time.time() - r.started, 1),
        "window": [ck.date_from.isoformat(), ck.date_to.isoformat()] if ck else None,
        "counts": {"crawled": len(ck.articles), "selected": len(ck.selected_ids),
                   "fetched": len(ck.fetched)} if ck else {},
        "reasons": reasons,
        "warnings": r.warnings(),
        "checks": [g.as_dict() for g in r.gates],
        "login": ck.login if ck else {},
        "missing_articles": (ck.fetch_report.get("failed") or []) if ck else [],
        "timings": r.timings,
        "usage": r.usage.summary(),
        "archive": str(r.run_dir) if r.run_dir else "",
        "files": [p.name for p in r.outputs.files()] if r.outputs else [],
        "delivered_to": str(r.delivered_to) if r.delivered_to else "",
    }


_TITLES = {"delivered": "전달 완료", "held": "검수 필요 — 자동 전달 보류",
           "failed": "실패 — 확인 필요", "skipped": "건너뜀", "dry_run": "시험 실행 완료"}


def _message(rep: dict, again: datetime | None = None) -> tuple[str, str]:
    """(subject, body). `again`: when a failed run will be tried once more."""
    c, u = rep.get("counts") or {}, rep.get("usage") or {}
    subject = f"[더벨 클리핑] {rep['run_date']} {_TITLES.get(rep['status'], rep['status'])}"
    if rep["status"] == "delivered":
        subject += f" · 기사 {c.get('fetched', 0)}건"
    lines = []
    if rep.get("window"):
        f, t = (datetime.fromisoformat(x) for x in rep["window"])
        lines.append(f"수집 범위: {f:%m-%d %H:%M} ~ {t:%m-%d %H:%M}")
    if c:
        lines.append(f"수집 {c.get('crawled', 0)}건 → 선정 {c.get('selected', 0)}건 → "
                     f"본문·PDF {c.get('fetched', 0)}건")
    if rep["reasons"]:
        lines.append("\n사유:")
        lines += [f" - {x}" for x in rep["reasons"]]
    if rep["warnings"]:
        lines.append("\n확인해 둘 점:")
        lines += [f" - {x}" for x in rep["warnings"]]
    if rep["status"] == "held":
        lines.append("\n더벨 News Clipper를 실행하면 첫 화면에 검수 대기 건이 보입니다. "
                     "확인을 마치면 자동으로 전달됩니다.")
    if rep["status"] == "failed":
        lines.append(f"\n{again:%H:%M}쯤 끝난 단계부터 다시 시도합니다 (트레이의 앱이 켜져 있을 때)."
                     if again else
                     "\n원인을 해결한 뒤 앱 첫 화면에서 다시 실행하면 끝난 단계부터 이어서 진행합니다.")
    if rep.get("delivered_to"):
        lines.append(f"\n전달 폴더: {rep['delivered_to']}")
    if rep.get("archive"):
        lines.append(f"보관 폴더: {rep['archive']}")
    if u.get("total_tokens"):
        cost = u.get("cost_usd_estimate")       # 0 when the model's price isn't known
        lines.append(f"AI 사용량: {u['total_tokens']:,} 토큰" + (f" · 약 ${cost:.2f}" if cost else "")
                     + "".join(f" · {claude_models.name(m)}" for m in u.get("models") or []))
    lines.append(f"소요 시간: {rep['elapsed_seconds'] / 60:.1f}분")
    return subject, "\n".join(lines)


def _finish(r: _Run, status: str, reasons: list[str], tell: bool = True, retry: bool = False) -> RunResult:
    """Record and report how the run ended. `retry`: a failure worth trying
    again by itself (app/auto/daily.py does)."""
    tell = tell and not r.opts.dry_run
    if tell:
        r.notes += claude_models.take_news()
    rep = _report(r, status, reasons, retry)
    before = state.read_status()
    _record(r, rep, before)
    again = None
    if retry and not r.opts.dry_run:
        from app.auto import daily
        again = daily.retry_at(r.clock())
    subject, body = _message(rep, again)
    logger.info(f"[자동] ===== 종료: {status} | {' / '.join(reasons) or '정상'} =====")

    # People already know today's run failed and is being tried again: the
    # next word is how it ends.
    if tell and not (again and rep["repeated"]):
        attach = [r.outputs.pdf] if (status == "delivered" and r.outputs) else []
        rep["notified"] = notify.send(subject, body, attach)
        if status == "delivered":
            _clear_alert(r)
        elif not notify.any_ok(rep["notified"]):
            _leave_alert(r, subject, body)

    if r.run_dir and status != "skipped":
        try:
            r.run_dir.mkdir(parents=True, exist_ok=True)
            (r.run_dir / "run_report.json").write_text(
                json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
            (r.run_dir / "run_report.txt").write_text(subject + "\n\n" + body + "\n", encoding="utf-8")
        except OSError as e:
            logger.warning(f"[자동] 실행 보고서를 쓰지 못했습니다: {e}")
    return RunResult(status, reasons, rep["warnings"], rep)


def _record(r: _Run, rep: dict, before: dict) -> None:
    """Leave the outcome in state/ for the app to show. `before`: the previous one."""
    rep["repeated"] = (rep["status"] == before.get("status") == "failed"
                       and rep["run_date"] == before.get("run_date"))
    out = {k: rep[k] for k in ("status", "run_date", "finished", "reasons", "warnings", "counts",
                               "retry", "repeated", "archive", "files", "delivered_to")}
    if r.opts.dry_run:
        state.write_trial(out)
    # "Nothing to do" must not hide the real outcome before it.
    elif rep["status"] != "skipped" or before.get("status") in (None, "skipped"):
        state.write_status(out)


def _alert_files(r: _Run) -> list[Path]:
    folders = [r.run_dir, Path(settings.DELIVERY_DIR) if settings.DELIVERY_DIR else None]
    return [Path(f) / f"확인필요_{r.run_date}.txt" for f in folders if f]


def _leave_alert(r: _Run, subject: str, body: str) -> None:
    """Nobody could be told. Leave a file where someone will trip over it."""
    text = subject + "\n\n" + body + "\n\n(알림을 보내지 못해 이 파일을 남깁니다.)\n"
    for path in _alert_files(r):
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        except OSError:
            pass


def _clear_alert(r: _Run) -> None:
    """A later try worked: the note about the earlier one would only mislead."""
    for path in _alert_files(r):
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass


# --- after a person confirmed a held run in the app --------------------------------------
def finish_pending(session: SessionState, outputs: Outputs) -> dict:
    """Deliver a reviewed draft and close the day. Returns a short result dict."""
    run_date = session.run_date or (session.date_to or datetime.now(KST)).date().isoformat()
    n = len(session.articles_with_content)
    result = {"run_date": run_date, "delivered_to": "", "error": ""}
    try:
        dest = deliver_mod.deliver(outputs.files(), run_date)
        result["delivered_to"] = str(dest) if dest else ""
    except OSError as e:
        result["error"] = str(e)
    if not result["error"]:
        _mark_delivered(run_date, session.date_to or datetime.now(KST),
                        [a.info.id for a in session.articles_with_content])
    subject = (f"[더벨 클리핑] {run_date} 검수 후 전달 완료 · 기사 {n}건" if not result["error"]
               else f"[더벨 클리핑] {run_date} 전달 폴더 복사 실패")
    body = (f"전달 폴더: {result['delivered_to'] or '(설정 없음 — 보관 폴더만)'}\n"
            f"보관 폴더: {session.output_dir}" if not result["error"]
            else f"{result['error']}\n보관 폴더: {session.output_dir}")
    result["notified"] = notify.send(subject, body, [outputs.pdf] if not result["error"] else [])
    state.write_status({"status": "delivered" if not result["error"] else "held",
                        "run_date": run_date, "finished": datetime.now(KST).isoformat(),
                        "reasons": [] if not result["error"] else [result["error"]],
                        "warnings": [], "counts": {"fetched": n}, "reviewed": True,
                        "archive": session.output_dir, "files": [p.name for p in outputs.files()],
                        "delivered_to": result["delivered_to"]})
    return result


# --- dead-man's switch ------------------------------------------------------------------------
def check(now: datetime | None = None) -> tuple[bool, str]:
    """Run a while after the scheduled time: did today's clipping happen?

    Returns (ok, message) and sends an alert when it did not."""
    setup_logging(settings.LOG_LEVEL, log_dir=settings.LOG_DIR,
                  keep_days=settings.LOG_KEEP_DAYS, name="auto")
    now = now or datetime.now(KST)
    if not is_business_day(now):
        return True, "영업일이 아닙니다"
    today, st = now.date().isoformat(), state.read_status()
    if st.get("run_date") == today and st.get("status") in ("delivered", "held", "skipped"):
        return True, f"오늘 실행 상태: {st['status']}"
    holder = state.RunLock().holder()
    if holder:
        began = datetime.fromtimestamp(float(holder.get("started", 0)), KST)
        msg = f"자동 클리핑이 아직 실행 중입니다 ({began:%H:%M} 시작)."
    elif st.get("run_date") == today:
        msg = "오늘 자동 클리핑이 실패 상태로 남아 있습니다: " + " / ".join(st.get("reasons") or ["사유 미상"])
    else:
        last = f"{st.get('run_date')} {st.get('status')}" if st else "기록 없음"
        msg = f"오늘 자동 클리핑이 실행되지 않았습니다 (마지막 기록: {last}). PC 전원과 작업 스케줄러를 확인해 주세요."
    logger.warning(f"[자동:확인] {msg}")
    sent = notify.send(f"[더벨 클리핑] {today} 미완료 알림", msg)
    if not notify.any_ok(sent) and settings.DELIVERY_DIR:
        try:
            p = Path(settings.DELIVERY_DIR)
            p.mkdir(parents=True, exist_ok=True)
            (p / f"확인필요_{today}.txt").write_text(msg + "\n", encoding="utf-8")
        except OSError:
            pass
    return False, msg
