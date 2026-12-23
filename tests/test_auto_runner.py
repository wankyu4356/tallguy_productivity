"""The unattended run, end to end, with the browser and the model replaced by
fakes. Real: checkpoints, quality checks, PDF/DOCX/ZIP build, delivery copy,
watermark, ledger, hold-for-review and the status file."""
import json
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from reportlab.pdfgen import canvas

from app.auto import gates as G
from app.auto import notify, runner, state
from app.config import settings
from app.models.schemas import (ArticleInfo, ArticleRecommendation, ArticleWithContent,
                                ClassificationCategory, ClassificationSubcategory,
                                ClassifiedOutput, SessionStatus)
from app.services import claude_models, llm_usage

KST = ZoneInfo("Asia/Seoul")
NOW = datetime(2026, 12, 17, 10, 10, tzinfo=KST)        # a Thursday


def _article(i):
    return ArticleInfo(id=f"a{i}", title=f"기사 제목 {i}", url=f"https://x/{i}",
                       category="Deal", subcategory="Deal",
                       published_at=datetime(2026, 12, 17, 8, 0, tzinfo=KST))


class World:
    """Everything outside the runner, scriptable per test."""

    def __init__(self, n=40, pick=8):
        self.articles = [_article(i) for i in range(n)]
        self.pick = pick
        self.calls = []
        self.logins = 0
        self.login_ok = True
        self.login_info = {"path": "site", "notice": "", "final": False}
        self.crawl_reports = [{"failed": [], "truncated": [], "crashed": False}]
        self.rec_failed = 0
        self.fetch_missing = set()
        self.session_dies_after = None
        self.classify = lambda arts: ClassifiedOutput(
            categories=[ClassificationCategory(name="Deal", subcategories=[
                ClassificationSubcategory(name="투자회수", articles=[a.info.id for a in arts])])],
            article_order=[a.info.id for a in arts])
        self.sent = []


@pytest.fixture
def world(monkeypatch, tmp_path):
    w = World()
    for name, sub in (("ARCHIVE_DIR", "archive"), ("STATE_DIR", "state"), ("LOG_DIR", "logs"),
                      ("AUTO_PROFILE_DIR", "profile")):
        monkeypatch.setattr(settings, name, tmp_path / sub)
    monkeypatch.setattr(settings, "DELIVERY_DIR", str(tmp_path / "share"))
    monkeypatch.setattr(settings, "AUTO_MODE", "full")
    monkeypatch.setattr(settings, "LLM_TOKEN_BUDGET", 0)
    monkeypatch.setattr(runner, "CRAWL_RETRY_WAIT", 0)
    monkeypatch.setattr(runner, "LOGIN_RETRY_WAIT", 0)
    monkeypatch.setattr(runner, "setup_logging", lambda *a, **k: None)
    monkeypatch.setattr(runner.preflight, "run", lambda: [])

    class FakeBrowser:
        def __init__(self):
            self.ctx, self.login = None, {}

        async def ensure(self):
            if self.ctx:
                return
            w.logins += 1
            self.login = dict(w.login_info)
            if not w.login_ok:
                raise runner.LoginFailed(w.login_info["notice"] or "로그인 실패")
            self.ctx = object()

        async def close(self):
            self.ctx = None

        def relogin(self, driver):
            return True

    async def crawl(browser, d_from, d_to, report):
        w.calls.append("crawl")
        rep = w.crawl_reports.pop(0) if len(w.crawl_reports) > 1 else w.crawl_reports[0]
        report.update(rep)
        return [] if rep.get("empty") else list(w.articles)

    async def recommend(articles):
        w.calls.append("recommend")
        return [ArticleRecommendation(article_id=a.id, recommended=i < w.pick or i < w.rec_failed,
                                      failed=i < w.rec_failed, reason="ok")
                for i, a in enumerate(articles)]

    async def fetch(browser, articles, pdf_dir, report):
        w.calls.append(f"fetch:{len(articles)}")
        pdf_dir.mkdir(parents=True, exist_ok=True)
        out, failed = [], []
        for n, a in enumerate(articles):
            if w.session_dies_after is not None and n >= w.session_dies_after:
                w.session_dies_after = None
                report.update(failed=[], relogins=0, session_died=True)
                return out
            if a.id in w.fetch_missing:
                failed.append({"id": a.id, "title": a.title, "reason": "PDF 생성 실패"})
                continue
            path = pdf_dir / f"{a.id}.pdf"
            c = canvas.Canvas(str(path)); c.drawString(72, 720, a.id); c.save()
            out.append(ArticleWithContent(info=a, content="본문 " * 200, pdf_path=str(path)))
        report.update(failed=failed, relogins=0, session_died=False)
        return out

    async def classify(arts):
        w.calls.append("classify")
        return w.classify(arts)

    monkeypatch.setattr(runner, "Browser", FakeBrowser)
    monkeypatch.setattr(runner, "_do_crawl", crawl)
    monkeypatch.setattr(runner, "_do_recommend", recommend)
    monkeypatch.setattr(runner, "_do_fetch", fetch)
    monkeypatch.setattr(runner, "_do_classify", classify)
    monkeypatch.setattr(notify, "send",
                        lambda subject, body, attachments=None:
                        (w.sent.append((subject, body, attachments or [])), {"webhook": "ok"})[1])
    w.tmp = tmp_path
    return w


async def _go(**kw):
    return await runner.run(runner.RunOptions(now=NOW, **kw))


async def test_clean_run_delivers_and_remembers(world):
    result = await _go()
    assert result.status == "delivered" and result.exit_code == 0
    assert world.logins == 1                                   # one login for crawl + fetch
    share = world.tmp / "share" / "2026-12-17"
    assert sorted(p.suffix for p in share.iterdir()) == [".docx", ".pdf", ".zip"]
    assert state.last_window_end() == datetime(2026, 12, 17, 10, 0, tzinfo=KST)
    assert state.ledger_seen() == {f"a{i}" for i in range(8)}
    assert state.read_status()["status"] == "delivered"
    subject, body, attached = world.sent[-1]
    assert "전달 완료" in subject and "기사 8건" in subject and attached[0].suffix == ".pdf"
    report = json.loads((world.tmp / "archive/2026-12-17/run_report.json").read_text("utf-8"))
    assert report["counts"] == {"crawled": 40, "selected": 8, "fetched": 8}
    assert all(c["ok"] for c in report["checks"])


async def test_second_start_the_same_day_does_nothing(world):
    await _go()
    world.calls.clear()
    again = await _go()
    assert again.status == "skipped" and world.calls == []
    assert state.read_status()["status"] == "delivered"        # not overwritten by "skipped"


async def test_weekend_is_skipped_unless_forced(world):
    saturday = datetime(2026, 12, 19, 10, 10, tzinfo=KST)
    r = await runner.run(runner.RunOptions(now=saturday))
    assert r.status == "skipped" and world.calls == [] and world.sent == []


async def test_login_refused_by_thebell_is_not_retried(world):
    world.login_ok = False
    world.login_info = {"path": "", "notice": "⚠ 더벨: 비밀번호가 일치하지 않습니다", "final": True}
    r = await _go()
    assert r.status == "failed" and r.exit_code == 1 and world.logins == 1
    assert "비밀번호" in world.sent[-1][1]


async def test_a_section_that_fails_twice_holds_the_run_for_review(world):
    world.crawl_reports = [{"failed": ["Finance"], "truncated": [], "crashed": False}]
    r = await _go()
    assert world.calls.count("crawl") == 2                     # retried once
    assert r.status == "held" and r.exit_code == 2
    assert any("Finance" in x for x in r.reasons)
    assert not (world.tmp / "share").exists()                  # nothing delivered
    session, meta = state.load_pending()
    assert session.status == SessionStatus.REVIEW_READY and meta["at"] == "index"
    assert session.origin == "auto" and len(session.articles_with_content) == 8
    assert state.last_window_end() is None                     # watermark not advanced
    assert "검수 필요" in world.sent[-1][0]


async def test_a_blip_in_one_section_recovers_on_the_retry(world):
    world.crawl_reports = [{"failed": ["Finance"], "truncated": [], "crashed": False},
                           {"failed": [], "truncated": [], "crashed": False}]
    assert (await _go()).status == "delivered"


async def test_nothing_crawled_is_a_failure_not_an_empty_clipping(world):
    world.crawl_reports = [{"failed": [], "truncated": [], "crashed": False, "empty": True}]
    r = await _go()
    assert r.status == "failed" and "recommend" not in world.calls


async def test_unjudged_articles_stop_before_any_pdf_is_fetched(world):
    world.rec_failed = 20
    r = await _go()
    assert r.status == "held" and not any(c.startswith("fetch") for c in world.calls)
    session, meta = state.load_pending()
    assert meta["at"] == "select" and session.status == SessionStatus.RECOMMEND_DONE
    assert session.selected_ids == []                          # the person chooses


async def test_a_missing_article_holds_instead_of_shipping_short(world):
    world.fetch_missing = {"a3"}
    r = await _go()
    assert r.status == "held" and any("기사 제목 3" in x for x in r.reasons)


async def test_missing_articles_within_the_allowance_still_deliver(world, monkeypatch):
    monkeypatch.setattr(settings, "GATE_MAX_FETCH_FAILED", 1)
    world.fetch_missing = {"a3"}
    r = await _go()
    assert r.status == "delivered" and r.report["counts"]["fetched"] == 7
    assert r.report["missing_articles"][0]["id"] == "a3"


async def test_browser_death_mid_fetch_reopens_and_finishes(world):
    world.session_dies_after = 3
    r = await _go()
    assert r.status == "delivered" and world.logins == 2
    assert [c for c in world.calls if c.startswith("fetch")] == ["fetch:8", "fetch:5"]


async def test_classification_fallback_is_never_delivered(world):
    world.classify = lambda arts: ClassifiedOutput(is_fallback=True, fallback_reason="API down")
    r = await _go()
    assert r.status == "held" and any("분류 실패" in x for x in r.reasons)


async def test_approve_mode_always_waits_for_a_person(world, monkeypatch):
    monkeypatch.setattr(settings, "AUTO_MODE", "approve")
    r = await _go()
    assert r.status == "held" and state.load_pending()[1]["at"] == "index"
    assert not (world.tmp / "share").exists()


async def test_relay_login_is_reported_but_does_not_block(world):
    world.login_info = {"path": "relay", "notice": "", "final": False}
    r = await _go()
    assert r.status == "delivered" and any("대리 전달" in x for x in r.warnings)
    assert "대리 전달" in world.sent[-1][1]


async def test_crash_after_crawl_resumes_without_crawling_again(world, monkeypatch):
    async def boom(articles):
        raise RuntimeError("API 연결 끊김")
    good = runner._do_recommend
    monkeypatch.setattr(runner, "_do_recommend", boom)
    first = await _go()
    assert first.status == "failed"
    monkeypatch.setattr(runner, "_do_recommend", good)
    world.calls.clear()
    second = await _go()
    assert second.status == "delivered" and "crawl" not in world.calls


async def test_token_budget_stops_the_run_and_hands_over_what_exists(world, monkeypatch):
    async def over(articles):
        raise llm_usage.TokenBudgetExceeded("토큰 상한 초과: 900,000 / 800,000")
    monkeypatch.setattr(runner, "_do_recommend", over)
    r = await _go()
    assert r.status == "held" and "토큰 상한" in r.reasons[0]
    assert state.load_pending()[1]["at"] == "select"


async def test_unreachable_share_keeps_the_files_and_says_so(world, monkeypatch):
    blocker = world.tmp / "share"
    blocker.write_text("not a folder")                         # mkdir will fail
    monkeypatch.setattr(runner.deliver_mod, "COPY_WAIT", 0)
    r = await _go()
    assert r.status == "held" and "보관 폴더" in r.reasons[0]
    assert list((world.tmp / "archive/2026-12-17").glob("*.pdf"))
    blocker.unlink()                                           # share is back
    world.calls.clear()
    again = await _go()
    assert again.status == "delivered" and world.calls == []   # only the copy was redone


async def test_yesterdays_articles_are_not_clipped_twice(world):
    await _go()
    world.calls.clear()
    friday = datetime(2026, 12, 18, 10, 10, tzinfo=KST)
    r = await runner.run(runner.RunOptions(now=friday))
    # Same 40 articles come back from the fake site; the 8 delivered are dropped.
    assert r.report["counts"]["crawled"] == 32


async def test_missed_days_extend_the_window_back_to_the_last_delivery(world):
    state.save_state(last_window_end=datetime(2026, 12, 15, 10, 0, tzinfo=KST).isoformat())
    d_from, d_to, note = runner.compute_window(NOW, state.last_window_end())
    assert d_from == datetime(2026, 12, 15, 10, 0, tzinfo=KST) and "공백" in note
    long_ago = datetime(2026, 11, 1, 10, 0, tzinfo=KST)
    d_from, _, note = runner.compute_window(NOW, long_ago)
    assert d_from == datetime(2026, 12, 12, 10, 0, tzinfo=KST) and "넘어" in note


async def test_news_about_the_model_is_told_once(world):
    news = "AI 모델을 새 버전으로 바꿨습니다: A → B"
    claude_models._save({**claude_models._load(), "news": [news]})
    await _go(dry_run=True)                                    # tells nobody, so it stays news
    await _go(force=True)
    assert news in world.sent[-1][1]
    await _go(force=True)
    assert news not in world.sent[-1][1]


async def test_dry_run_builds_but_delivers_and_notifies_nothing(world):
    r = await _go(dry_run=True)
    assert r.status == "dry_run" and world.sent == []
    assert not (world.tmp / "share").exists() and state.read_status() == {}
    # It has a folder of its own: a finished day's files stay what they were.
    assert list((world.tmp / "archive/2026-12-17 시험").glob("*.zip"))
    assert not (world.tmp / "archive/2026-12-17").exists()
    assert state.read_trial()["status"] == "dry_run"
    assert len(state.read_trial()["files"]) == 3
    world.calls.clear()
    await _go(dry_run=True)                        # again: everything is tried again
    assert world.calls[0] == "crawl"


async def test_two_runs_cannot_overlap(world):
    lock = state.RunLock()
    assert lock.acquire()
    try:
        r = await _go()
        assert r.status == "skipped" and world.calls == []
    finally:
        lock.release()


async def test_reviewed_draft_is_delivered_by_the_app(world, monkeypatch):
    monkeypatch.setattr(settings, "AUTO_MODE", "approve")
    await _go()
    session, _ = state.load_pending()
    from app.services.outputs import build_outputs, date_label
    outputs = build_outputs(Path(session.output_dir), session.classification,
                            session.articles_with_content, date_label(session.date_to))
    result = runner.finish_pending(session, outputs)
    assert result["error"] == "" and Path(result["delivered_to"]).name == "2026-12-17"
    assert state.load_pending() is None
    assert state.read_status()["status"] == "delivered" and state.read_status()["reviewed"]
    assert state.last_window_end() == datetime(2026, 12, 17, 10, 0, tzinfo=KST)


# --- dead-man's switch -----------------------------------------------------------
def test_check_is_quiet_after_a_delivery_and_loud_otherwise(world):
    ok, msg = runner.check(NOW)
    assert not ok and "실행되지 않았습니다" in msg and "미완료" in world.sent[-1][0]
    state.write_status({"status": "delivered", "run_date": "2026-12-17"})
    world.sent.clear()
    assert runner.check(NOW)[0] and world.sent == []
    state.write_status({"status": "failed", "run_date": "2026-12-17", "reasons": ["로그인 실패"]})
    ok, msg = runner.check(NOW)
    assert not ok and "로그인 실패" in msg


def test_failed_notification_leaves_a_file_in_the_share(world, monkeypatch):
    monkeypatch.setattr(notify, "send", lambda *a, **k: {"webhook": "URLError: down"})
    assert not runner.check(NOW)[0]
    assert (world.tmp / "share" / "확인필요_2026-12-17.txt").exists()


# --- gates ---------------------------------------------------------------------------
def test_gate_wording_names_what_is_wrong():
    g = G.crawl_gates([1, 2, 3], {"failed": ["Deal"], "truncated": ["Invest"]})
    assert [x.ok for x in g] == [False, False, False]
    assert "Deal" in g[1].detail and "Invest" in g[2].detail
    assert G.failed(G.login_gates({"path": "relay"}), blocking=False)
    assert not G.failed(G.login_gates({"path": "site"}), blocking=False)


# --- started by a clock (app/auto/daily.py says when) ------------------------------------
@pytest.fixture
def clocked(world, monkeypatch):
    """The daily run is on since the Monday, set for `at`."""
    from app.auto import schedule
    monkeypatch.setattr(runner.preflight, "wait_for_network", lambda: world.calls.append("network"))
    for name in ("ANTHROPIC_API_KEY", "THEBELL_ID", "THEBELL_PW"):
        monkeypatch.setattr(settings, name, "x")

    def at(hhmm="10:10"):
        monkeypatch.setattr(settings, "AUTO_RUN_TIME", hhmm)
        schedule._save(enabled=True, armed_at=(NOW - timedelta(days=3)).isoformat(), error="")
        return world
    return at


def _on(day, hour, minute=0):
    return datetime(2026, 12, day, hour, minute, tzinfo=KST)


async def _clock(now):
    return await runner.run(runner.RunOptions(now=now, scheduled=True))


async def test_without_an_account_a_clock_start_says_so_at_once(clocked, monkeypatch):
    world = clocked()
    monkeypatch.setattr(settings, "THEBELL_ID", "")
    monkeypatch.setattr(runner.preflight, "run", lambda: [G.Gate("더벨 계정", False, "없음")])
    r = await _clock(_on(17, 10, 10))
    assert r.status == "failed" and "더벨 계정" in r.reasons[0] and "network" not in world.calls


async def test_a_clock_start_waits_for_the_network_and_delivers(clocked):
    world = clocked()
    assert (await _clock(_on(17, 10, 10))).status == "delivered"
    assert world.calls[0] == "network" and state.progress() is None


@pytest.mark.parametrize("now", [_on(17, 9), _on(17, 19), _on(19, 10, 30)])
async def test_a_clock_start_at_the_wrong_time_leaves_no_trace(clocked, now):
    """Windows makes up for missed starts whenever it can: before today's own
    time, late at night, on a Saturday."""
    world = clocked()
    assert (await _clock(now)).status == "skipped"
    assert world.calls == [] and world.sent == [] and state.read_status() == {}


async def test_a_clock_start_after_the_switch_went_off_does_nothing(clocked):
    from app.auto import schedule
    world = clocked()
    schedule._save(enabled=False)
    assert (await _clock(_on(17, 10, 10))).status == "skipped" and world.calls == []


async def test_a_run_set_for_before_ten_loses_nothing(clocked):
    """At 08:00 there is no news up to 10:00 yet: it goes into the next run."""
    world = clocked("08:00")
    assert (await _clock(_on(16, 8))).status == "delivered"
    assert state.last_window_end() == _on(16, 8)
    world.articles = [_article(i) for i in range(50, 90)]
    result = await _clock(_on(17, 8))
    assert result.status == "delivered" and not any("공백" in w for w in result.warnings)
    assert [datetime.fromisoformat(t) for t in result.report["window"]] == [_on(16, 8), _on(17, 8)]


async def test_a_passing_failure_is_told_once_and_the_retry_tells_how_it_ended(clocked):
    world = clocked()
    good = world.crawl_reports
    world.crawl_reports = [{"empty": True, "failed": [], "truncated": [], "crashed": True}]
    first = await _clock(_on(17, 10, 10))
    assert first.status == "failed" and state.read_status()["retry"]
    assert len(world.sent) == 1 and "쯤 끝난 단계부터 다시 시도합니다" in world.sent[0][1]
    await _clock(_on(17, 10, 26))
    assert len(world.sent) == 1 and state.read_status()["repeated"]
    world.crawl_reports = good
    assert (await _clock(_on(17, 10, 42))).status == "delivered"
    assert len(world.sent) == 2 and "전달 완료" in world.sent[1][0]


async def test_a_refused_login_is_not_worth_a_retry(clocked):
    world = clocked()
    world.login_ok, world.login_info = False, {"path": "", "notice": "비밀번호가 다릅니다", "final": True}
    assert (await _clock(_on(17, 10, 10))).status == "failed"
    assert not state.read_status()["retry"] and "앱 첫 화면에서 다시 실행" in world.sent[-1][1]


async def test_doing_nothing_does_not_hide_how_today_went(clocked):
    clocked()
    assert (await _clock(_on(17, 10, 10))).status == "delivered"
    assert (await _go()).status == "skipped"
    assert state.read_status()["status"] == "delivered"
