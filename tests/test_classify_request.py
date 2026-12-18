"""Classification: request layout (cached prefix), compact reply, no forced
re-run, budget, and learning from human edits. No API key needed."""
import json
from types import SimpleNamespace

import pytest

from app.models.schemas import ArticleInfo, ArticleWithContent
from app.services import eval_store, learned, llm_classifier as lc, llm_usage, taxonomy


def _arts(n):
    return [ArticleWithContent(
        info=ArticleInfo(id=f"a{i}", title=f"제목 {i}", url=f"https://x/{i}",
                         category="Deal", subcategory="M&A"),
        content=f"본문 {i} " * 400) for i in range(1, n + 1)]


class _Stub:
    def __init__(self, replies):
        self.replies, self.calls = list(replies), []

    async def create(self, **kw):
        self.calls.append(kw)
        r = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        if isinstance(r, Exception):
            raise r
        return SimpleNamespace(
            content=[SimpleNamespace(type="text", text=json.dumps(r))], stop_reason="end_turn",
            usage=SimpleNamespace(input_tokens=1000, output_tokens=50,
                                  cache_read_input_tokens=0, cache_creation_input_tokens=0))


@pytest.fixture(autouse=True)
def _env(monkeypatch, tmp_path):
    monkeypatch.setattr(lc, "_UNSUPPORTED", {})
    monkeypatch.setattr(lc.settings, "ANTHROPIC_API_KEY", "test")
    monkeypatch.setattr(eval_store, "eval_dir", lambda: tmp_path)
    llm_usage.start_run(0)


def _install(monkeypatch, *replies):
    stub = _Stub(replies)
    monkeypatch.setattr(lc, "_get_async_client", lambda: SimpleNamespace(messages=stub))
    return stub


_GOOD = {"items": [{"n": 2, "c": "cr_funds", "t": 2}, {"n": 1, "c": "exit", "t": 1},
                   {"n": 3, "c": "ind_etc", "t": 3}]}
EXIT = "M&A와 자본시장 > 투자금 회수"
FUNDS = "협업 운용사와 NPL 경쟁사 > 구조조정 펀드"
IND_ETC = "피투자회사 동향 > 피투자회사 업종 동향 > 기타 업종"
PARKED = "M&A와 자본시장 > 기타 자본시장 동향"


def _where(result):
    out = {}
    for cat in result.categories:
        for aid in cat.articles:
            out[aid] = cat.name
        for sub in cat.subcategories:
            for aid in sub.articles:
                out[aid] = f"{cat.name} > {sub.name}"
            for it in sub.sub_items:
                for aid in it.articles:
                    out[aid] = f"{cat.name} > {sub.name} > {it.name}"
    return out


async def test_compact_reply_lands_in_the_right_sections(monkeypatch):
    _install(monkeypatch, _GOOD)
    result = await lc.classify_articles(_arts(3))
    assert _where(result) == {"a1": EXIT, "a2": FUNDS, "a3": IND_ETC}
    assert not result.is_fallback and result.unclassified_count == 0
    # Reading order follows the table of contents: 2 (피투자회사) → 5 (M&A) → 6 (운용사).
    assert result.article_order == ["a3", "a1", "a2"]
    # Every heading is there even when empty: six categories, fixed order.
    assert [c.name for c in result.categories] == [c.name for c in taxonomy.current().categories]


async def test_stable_prefix_is_cached_and_the_rules_are_not_resent_per_article(monkeypatch):
    stub = _install(monkeypatch, _GOOD)
    await lc.classify_articles(_arts(3))
    kw = stub.calls[0]
    assert kw["system"][0]["cache_control"] == {"type": "ephemeral"}
    rules = lc.classify_rules()
    assert rules in kw["system"][0]["text"]
    blocks = kw["messages"][0]["content"]
    assert blocks[0]["cache_control"] == {"type": "ephemeral"} and "[1] 제목" in blocks[0]["text"]
    assert "cache_control" not in blocks[1]
    assert rules not in blocks[0]["text"] + blocks[1]["text"]


async def test_the_contents_follow_the_industry_setting(monkeypatch):
    """Headings, schema and prompt all come from the industries chosen on the
    settings page; a code for an industry that is switched off is not taken."""
    stub = _install(monkeypatch, {"items": [{"n": 1, "c": "ind_bio", "t": 3},
                                            {"n": 2, "c": "ind_semi", "t": 3},
                                            {"n": 3, "c": "exit", "t": 2}]})
    monkeypatch.setattr(lc.settings, "TOC_INDUSTRIES", "ind_bio")
    result = await lc.classify_articles(_arts(3))
    kw = stub.calls[0]
    enum = kw["output_config"]["format"]["schema"]["properties"]["items"]["items"]["properties"]["c"]["enum"]
    assert "ind_bio" in enum and "ind_semi" not in enum
    assert "[ind_bio]" in kw["system"][0]["text"] and "[ind_semi]" not in kw["system"][0]["text"]
    where = _where(result)
    assert where["a1"] == "피투자회사 동향 > 피투자회사 업종 동향 > 바이오·제약"
    assert where["a3"] == EXIT
    # A code outside today's contents is asked about again, then parked.
    assert where["a2"] == PARKED and result.unclassified_count == 1
    industry = result.categories[1].subcategories[2]
    assert [i.name for i in industry.sub_items] == ["바이오·제약", "기타 업종"]


async def test_effort_follows_the_setting_and_rises_for_a_requested_redo(monkeypatch):
    stub = _install(monkeypatch, _GOOD)
    monkeypatch.setattr(lc.settings, "CLASSIFY_EFFORT", "medium")
    await lc.classify_articles(_arts(3))
    await lc.classify_articles(_arts(3), strict=True, previous_issues="비어 있음: 투자회수")
    assert [c["output_config"]["effort"] for c in stub.calls] == ["medium", "high"]
    # The redo reuses the cached prefix: same system, same article block.
    assert stub.calls[0]["system"] == stub.calls[1]["system"]
    assert stub.calls[0]["messages"][0]["content"][0] == stub.calls[1]["messages"][0]["content"][0]
    assert "비어 있음: 투자회수" in stub.calls[1]["messages"][0]["content"][1]["text"]


async def test_body_length_setting_is_applied(monkeypatch):
    stub = _install(monkeypatch, _GOOD)
    monkeypatch.setattr(lc.settings, "CLASSIFY_BODY_CHARS", 300)
    await lc.classify_articles(_arts(3))
    short = len(stub.calls[0]["messages"][0]["content"][0]["text"])
    monkeypatch.setattr(lc.settings, "CLASSIFY_BODY_CHARS", 1500)
    await lc.classify_articles(_arts(3))
    assert short < len(stub.calls[1]["messages"][0]["content"][0]["text"]) / 3


async def test_empty_categories_do_not_trigger_a_second_paid_call(monkeypatch):
    stub = _install(monkeypatch, {"items": [{"n": n, "c": "exit", "t": 2} for n in (1, 2, 3)]})
    result = await lc.classify_articles(_arts(3))
    assert len(stub.calls) == 1 and not result.is_fallback
    assert "모든 하위 카테고리" not in stub.calls[0]["messages"][0]["content"][1]["text"]


async def test_articles_the_model_skipped_are_counted(monkeypatch):
    _install(monkeypatch, {"items": [{"n": 1, "c": "exit", "t": 1}]})
    result = await lc.classify_articles(_arts(3))
    assert result.unclassified_count == 2
    assert _where(result)["a2"] == PARKED                  # parked, and reported
    assert taxonomy.path_of(taxonomy.FALLBACK_CODE) == PARKED


async def test_skipped_articles_get_one_small_follow_up_call(monkeypatch):
    stub = _install(monkeypatch, {"items": [{"n": 1, "c": "exit", "t": 1}]},
                    {"items": [{"n": 2, "c": "cr_funds", "t": 2},
                               {"n": 3, "c": "ind_semi", "t": 3},
                               {"n": 1, "c": "market_etc", "t": 4}]})     # n=1 was not asked for
    result = await lc.classify_articles(_arts(3))
    assert len(stub.calls) == 2 and result.unclassified_count == 0
    where = _where(result)
    assert where["a1"] == EXIT                             # first answer stands
    assert where["a2"] == FUNDS
    follow_up = stub.calls[1]["messages"][0]["content"]
    assert "[2] 제목" in follow_up and "[1] 제목" not in follow_up      # only the missing ones
    assert stub.calls[1]["system"] == stub.calls[0]["system"]           # cached rules reused


async def test_garbage_then_good_reply_recovers(monkeypatch):
    monkeypatch.setattr(lc.asyncio, "sleep", lambda *_: _noop())
    stub = _install(monkeypatch, {"items": [{"n": 99, "c": "nope", "t": 1}]}, _GOOD)
    result = await lc.classify_articles(_arts(3))
    assert len(stub.calls) == 2 and not result.is_fallback


async def _noop():
    return None


async def test_total_failure_falls_back_and_says_so(monkeypatch):
    monkeypatch.setattr(lc.asyncio, "sleep", lambda *_: _noop())
    _install(monkeypatch, RuntimeError("down"))
    result = await lc.classify_articles(_arts(3))
    assert result.is_fallback and "down" in result.fallback_reason


async def test_budget_exhaustion_is_raised_not_swallowed(monkeypatch):
    _install(monkeypatch, _GOOD)
    t = llm_usage.start_run(budget=10)
    t.record("x", "m", SimpleNamespace(input_tokens=11, output_tokens=0))
    with pytest.raises(llm_usage.TokenBudgetExceeded):
        await lc.classify_articles(_arts(3))


def test_cost_estimate_counts_cache_and_batch_discounts():
    t = llm_usage.UsageTracker()
    u = SimpleNamespace(input_tokens=1_000_000, output_tokens=0,
                        cache_read_input_tokens=1_000_000, cache_creation_input_tokens=0)
    assert t.record("s", "claude-sonnet-5", u).cost == pytest.approx(2.0 + 0.2)
    assert t.record("s", "claude-sonnet-5", u, batch=True).cost == pytest.approx(1.1)
    assert t.summary()["stages"]["s"]["calls"] == 2


# --- learning from what people changed ---------------------------------------

async def test_human_corrections_become_prompt_examples(monkeypatch):
    stub = _install(monkeypatch, _GOOD)
    await lc.classify_articles(_arts(3))                    # model: a1 → exit
    eval_store.save("index_final", {"taxonomy": taxonomy.VERSION, "placement": {
        "a1": FUNDS,                                        # person moved it
        "a2": FUNDS,                                        # unchanged
        "a3": "피투자회사 동향 > 피투자회사 업종 동향"}})       # dropped on the heading itself
    assert learned.classification_corrections() == [("제목 1", "exit", "cr_funds")]

    await lc.classify_articles(_arts(3))
    text = stub.calls[-1]["system"][0]["text"]
    assert '"제목 1" → cr_funds' in text


async def test_edits_made_under_an_earlier_table_of_contents_are_not_learned(monkeypatch):
    _install(monkeypatch, _GOOD)
    eval_store.save("classify", {"articles": [{"id": "a1", "title": "옛 기사"}],
                                 "placement": {"a1": "exit"}})            # no taxonomy tag
    eval_store.save("index_final", {"placement": {"a1": "Fundraising, LP 이슈 및 GP 선정"}})
    eval_store.save("recommend", {"articles": [{"id": "a1", "title": "옛 기사"}],
                                  "picked": [], "failed": []})
    eval_store.save("select_final", {"selected": ["a1"]})
    assert learned.classification_corrections() == []
    assert learned.selection_corrections() == ([], [])


def test_selection_edits_are_split_into_added_and_removed():
    eval_store.save("recommend", {
        "taxonomy": taxonomy.VERSION,
        "articles": [{"id": f"a{i}", "title": f"제목 {i}"} for i in range(1, 6)],
        "picked": ["a1", "a2"], "failed": []})
    eval_store.save("select_final", {"taxonomy": taxonomy.VERSION, "selected": ["a1", "a3"], "all": []})
    assert learned.selection_corrections() == (["제목 3"], ["제목 2"])
    block = learned.recommend_examples_block()
    assert "제목 3" in block and "제목 2" in block


def test_learning_can_be_switched_off(monkeypatch):
    eval_store.save("recommend", {"articles": [{"id": "a1", "title": "t"}], "picked": [], "failed": []})
    eval_store.save("select_final", {"selected": ["a1"]})
    monkeypatch.setattr(learned.settings, "LEARN_FROM_EDITS", 0)
    assert learned.recommend_examples_block() == "" and learned.classify_examples_block() == ""
