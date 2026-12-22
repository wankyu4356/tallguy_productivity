"""Triage: batches fan out, the model returns only its picks, and the final
choice is made across the whole day's articles. The Anthropic client is
stubbed, so these run without an API key."""
import asyncio
import json
import re
from types import SimpleNamespace

import pytest

from app.models.schemas import ArticleInfo
from app.services import llm_classifier as lc
from app.services import llm_usage


def _articles(n: int) -> list[ArticleInfo]:
    return [ArticleInfo(id=f"a{i}", title=f"제목 {i}", url=f"https://x/{i}",
                        category="Deal", subcategory="Deal") for i in range(n)]


class _StubMessages:
    """Scores every listed article 3 unless `score` says otherwise."""
    def __init__(self, rec, delay=0.02, fail_first_n=None, score=None, reject=None):
        self.rec, self.delay = rec, delay
        self.fail_first_n = fail_first_n or set()
        self.score = score or (lambda n: 3)
        self.reject = reject            # callable(kwargs) -> Exception | None

    async def create(self, **kwargs):
        if self.reject and (err := self.reject(kwargs)):
            self.rec["rejected"].append(kwargs)
            raise err
        prompt = kwargs["messages"][0]["content"]
        nums = [int(m) for m in re.findall(r"^\[(\d+)\]", prompt, re.M)]
        self.rec["inflight"] += 1
        self.rec["peak"] = max(self.rec["peak"], self.rec["inflight"])
        self.rec["kwargs"].append(kwargs)
        try:
            await asyncio.sleep(self.delay)
            if nums and nums[0] in self.fail_first_n:
                raise RuntimeError("boom")
            picks = [{"n": n, "s": self.score(n), "r": "ok"} for n in nums if self.score(n) >= 2]
            return SimpleNamespace(
                content=[SimpleNamespace(type="text", text=json.dumps({"picks": picks}))],
                usage=SimpleNamespace(input_tokens=100, output_tokens=10,
                                      cache_read_input_tokens=0, cache_creation_input_tokens=0))
        finally:
            self.rec["inflight"] -= 1


@pytest.fixture(autouse=True)
def _fresh(monkeypatch, tmp_path):
    monkeypatch.setattr(lc, "_UNSUPPORTED", {})
    monkeypatch.setattr(lc, "_save_eval", lambda *a, **k: None)
    monkeypatch.setattr(lc, "RECOMMEND_RETRY_WAIT", 0)
    monkeypatch.setattr(lc, "_learned", lambda kind: "")
    llm_usage.start_run(budget=0)


def _install(monkeypatch, **kw):
    rec = {"inflight": 0, "peak": 0, "kwargs": [], "rejected": []}
    monkeypatch.setattr(lc, "_get_async_client",
                        lambda: SimpleNamespace(messages=_StubMessages(rec, **kw)))
    return rec


async def test_batches_run_concurrently_and_are_capped(monkeypatch):
    rec = _install(monkeypatch)
    arts = _articles(lc.RECOMMEND_BATCH_SIZE * (lc.RECOMMEND_CONCURRENCY + 3))
    recs = await lc.recommend_articles(arts)
    assert 1 < rec["peak"] <= lc.RECOMMEND_CONCURRENCY
    assert [r.article_id for r in recs] == [a.id for a in arts]


async def test_only_picks_come_back_and_the_rest_are_not_recommended(monkeypatch):
    _install(monkeypatch, score=lambda n: 3 if n % 4 == 0 else 0)
    recs = await lc.recommend_articles(_articles(40))
    assert sum(r.recommended for r in recs) == 10
    assert all(r.reason == "" for r in recs if not r.recommended)   # no tokens spent on rejects


async def test_final_choice_is_global_best_first(monkeypatch):
    # Articles 1-20 (one batch) all score 3; the rest score 2. A per-batch quota
    # would have cut the strong batch and padded with weaker ones.
    _install(monkeypatch, score=lambda n: 3 if n <= 20 else 2)
    recs = await lc.recommend_articles(_articles(60), max_count=20)
    assert [r.article_id for r in recs if r.recommended] == [f"a{i}" for i in range(20)]


async def test_small_target_no_longer_rounds_down_to_zero(monkeypatch):
    # 5 of 200 used to become int(0.5) = "about 0" per batch of 20.
    _install(monkeypatch)
    recs = await lc.recommend_articles(_articles(200), max_count=5)
    assert sum(r.recommended for r in recs) == 5


async def test_a_batch_that_keeps_failing_is_narrowed_down_and_flagged(monkeypatch):
    _install(monkeypatch, fail_first_n={1})
    recs = await lc.recommend_articles(_articles(lc.RECOMMEND_BATCH_SIZE * 2))
    first = recs[:lc.RECOMMEND_RETRY_SIZE]                    # the piece the trouble is in
    assert all(r.failed and r.recommended for r in first)     # shown for manual choice
    assert "수동 선택" in first[0].reason
    assert not any(r.failed for r in recs[lc.RECOMMEND_RETRY_SIZE:])


async def test_progress_reports_every_batch(monkeypatch):
    _install(monkeypatch)
    seen = []
    await lc.recommend_articles(_articles(lc.RECOMMEND_BATCH_SIZE * 3),
                                on_step=lambda c, t, d="": seen.append((c, t)))
    assert [c for c, _ in seen] == [0, 1, 2, 3] and {t for _, t in seen} == {3}


async def test_low_effort_and_a_schema_are_requested(monkeypatch):
    rec = _install(monkeypatch)
    await lc.recommend_articles(_articles(3))
    oc = rec["kwargs"][0]["output_config"]
    assert oc["effort"] == "low" and oc["format"]["type"] == "json_schema"


async def test_unsupported_feature_is_dropped_once_then_remembered(monkeypatch):
    rec = _install(monkeypatch, reject=lambda kw: TypeError("unexpected keyword 'format'")
                   if "format" in kw.get("output_config", {}) else None)
    recs = await lc.recommend_articles(_articles(lc.RECOMMEND_BATCH_SIZE * 3))
    assert sum(r.recommended for r in recs) == lc.RECOMMEND_BATCH_SIZE * 3
    assert "format" in lc._UNSUPPORTED[lc.settings.CLAUDE_MODEL]
    assert all("format" not in kw["output_config"] for kw in rec["kwargs"])
    assert all(kw["output_config"]["effort"] == "low" for kw in rec["kwargs"])   # kept


async def test_budget_stops_the_run_instead_of_recommending_everything(monkeypatch):
    _install(monkeypatch)
    llm_usage.start_run(budget=150)          # the first call uses 110
    with pytest.raises(llm_usage.TokenBudgetExceeded):
        # concurrency 1 so the second batch sees the first one's usage
        monkeypatch.setattr(lc, "RECOMMEND_CONCURRENCY", 1)
        await lc.recommend_articles(_articles(lc.RECOMMEND_BATCH_SIZE * 4))
        llm_usage.tracker().check_budget()


async def test_usage_is_recorded_per_call(monkeypatch):
    _install(monkeypatch)
    t = llm_usage.start_run()
    await lc.recommend_articles(_articles(lc.RECOMMEND_BATCH_SIZE * 2))
    s = t.summary()
    assert s["stages"]["recommend"]["calls"] == 2 and s["total_tokens"] == 220


async def test_triage_model_can_differ_from_the_main_model(monkeypatch):
    rec = _install(monkeypatch)
    monkeypatch.setattr(lc.settings, "RECOMMEND_MODEL", "claude-haiku-4-5")
    await lc.recommend_articles(_articles(3))
    assert rec["kwargs"][0]["model"] == "claude-haiku-4-5"


async def test_batch_api_is_used_when_enabled_and_falls_back_per_request(monkeypatch):
    rec = _install(monkeypatch)
    monkeypatch.setattr(lc.settings, "LLM_USE_BATCH", True)
    submitted = {}

    class _Batches:
        async def create(self, requests):
            submitted["requests"] = requests
            return SimpleNamespace(id="batch_1", processing_status="ended")
        async def retrieve(self, _id):
            return SimpleNamespace(id="batch_1", processing_status="ended")
        async def results(self, _id):
            async def gen():
                for r in submitted["requests"][:-1]:      # the last one "errored"
                    nums = [int(m) for m in re.findall(r"^\[(\d+)\]", r["params"]["messages"][0]["content"], re.M)]
                    msg = SimpleNamespace(
                        content=[SimpleNamespace(type="text", text=json.dumps(
                            {"picks": [{"n": n, "s": 3, "r": "ok"} for n in nums]}))],
                        usage=SimpleNamespace(input_tokens=50, output_tokens=5))
                    yield SimpleNamespace(custom_id=r["custom_id"],
                                          result=SimpleNamespace(type="succeeded", message=msg))
            return gen()

    client = SimpleNamespace(messages=_StubMessages(rec))
    client.messages.batches = _Batches()
    monkeypatch.setattr(lc, "_get_async_client", lambda: client)
    t = llm_usage.start_run()

    recs = await lc.recommend_articles(_articles(lc.RECOMMEND_BATCH_SIZE * 3), use_batch=True)

    assert len(submitted["requests"]) == 3
    assert len(rec["kwargs"]) == 1                      # only the errored one went live
    assert all(r.recommended and not r.failed for r in recs)
    assert sum(c.batch for c in t.calls) == 2


async def test_a_transient_batch_failure_is_retried_once(monkeypatch):
    monkeypatch.setattr(lc, "RECOMMEND_RETRY_WAIT", 0)
    rec = {"inflight": 0, "peak": 0, "kwargs": [], "rejected": []}
    stub = _StubMessages(rec, fail_first_n={1})
    monkeypatch.setattr(lc, "_get_async_client", lambda: SimpleNamespace(messages=stub))
    orig = stub.create

    async def flaky(**kw):
        try:
            return await orig(**kw)
        finally:
            stub.fail_first_n = set()        # only the first attempt fails
    stub.create = flaky
    recs = await lc.recommend_articles(_articles(lc.RECOMMEND_BATCH_SIZE * 2))
    assert not any(r.failed for r in recs) and all(r.recommended for r in recs)
