"""Recall first: watchlist names are always kept, the model's 1s fill a set
count, and articles with restructuring words get a second look. Company names
here are made up."""
import json
import re
from types import SimpleNamespace

import pytest

from app.models.schemas import ArticleInfo
from app.services import llm_classifier as lc
from app.services import llm_usage, watchlist

SECOND = "1차 선별에서 빠졌지만"


def _art(i: int, title: str, summary: str = "") -> ArticleInfo:
    return ArticleInfo(id=f"a{i}", title=title, url=f"https://x/{i}", category="Deal",
                       subcategory="Deal", summary=summary)


class _Model:
    """Scores by title: `first(title)` on the first pass, `again(title)` on a second look."""
    def __init__(self, first, again=None, fail_again=False):
        self.first, self.again, self.fail_again = first, again or first, fail_again
        self.prompts: list[str] = []

    async def create(self, **kwargs):
        prompt = kwargs["messages"][0]["content"]
        self.prompts.append(prompt)
        second = SECOND in prompt
        if second and self.fail_again:
            raise RuntimeError("boom")
        judge = self.again if second else self.first
        picks = []
        for n, title in re.findall(r"^\[(\d+)\] (.+?) \|", prompt, re.M):
            s = judge(title)
            if s >= 1:
                picks.append({"n": int(n), "s": s, "r": f"모델:{s}"})
        return SimpleNamespace(
            content=[SimpleNamespace(type="text", text=json.dumps({"picks": picks}))],
            usage=SimpleNamespace(input_tokens=100, output_tokens=10,
                                  cache_read_input_tokens=0, cache_creation_input_tokens=0))


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    monkeypatch.setattr(lc, "_UNSUPPORTED", {})
    monkeypatch.setattr(lc, "_save_eval", lambda *a, **k: None)
    monkeypatch.setattr(lc, "RECOMMEND_RETRY_WAIT", 0)
    monkeypatch.setattr(lc, "_learned", lambda kind: "")
    llm_usage.start_run(budget=0)


def _install(monkeypatch, model: _Model) -> _Model:
    monkeypatch.setattr(lc, "_get_async_client", lambda: SimpleNamespace(messages=model))
    return model


WATCH = {"self": ["유암코"], "hints": {}, "companies": [
    {"name": "한빛정밀", "aliases": ["HB정밀"], "group": "buyout", "caution": "", "must": [], "unsearched": []},
    {"name": "대양", "aliases": [], "group": "other", "caution": "같은 이름의 다른 회사가 있음",
     "must": ["제지"], "unsearched": []},
    {"name": "누리", "aliases": [], "group": "other", "caution": "회사가 특정되지 않음", "must": [], "unsearched": []},
    {"name": "가온테크", "aliases": ["가온"], "group": "sale", "caution": "", "must": [], "unsearched": ["가온"]},
], "partners": [{"name": "다솜빛PE", "aliases": ["다솜빛프라이빗에쿼티"], "must": []}], "npl_peers": []}


# --- the matcher -----------------------------------------------------------------

@pytest.mark.parametrize("title, hit", [
    ("한빛 정밀, 2차전지 소재 증설", "Buy-out 피투자회사: 한빛정밀"),
    ("hb정밀 공장 매각설", "Buy-out 피투자회사: 한빛정밀"),
    ("대양제지, 매각 착수", "피투자회사: 대양"),
    ("대양 해운 실적 개선", None),               # same name, no context word
    ("누리 지분 매각", None),                    # the team could not tell which company
    ("가온 그룹 신사업", None),                  # a spelling the team's search avoids
    ("가온테크 매각 본입찰", "매각 추진 피투자회사: 가온테크"),
    ("다솜빛 프라이빗에쿼티, 3호 펀드 결성", "Co-GP 파트너: 다솜빛PE"),
    ("연합자산관리, 3분기 NPL 입찰 낙찰", "유암코"),
])
def test_names_are_matched_with_care(title, hit):
    got = watchlist.must_picks([_art(1, title)], WATCH)
    assert (got["a1"][1] if got else None) == hit


def test_uamco_is_kept_even_without_a_watchlist():
    assert watchlist.must_picks([_art(1, "UAMCO, 구조조정 펀드 출자")], {}) == {"a1": (3, "유암코")}
    assert watchlist.must_picks([_art(1, "STAUAMCO 아님")], {}) == {}


# --- the recommender ----------------------------------------------------------------

async def test_watchlist_articles_survive_a_model_that_skips_them(monkeypatch):
    monkeypatch.setattr(watchlist, "load", lambda: WATCH)
    model = _install(monkeypatch, _Model(first=lambda t: 0))
    arts = [_art(1, "한빛정밀 회생 신청 검토"), _art(2, "다른 회사 신제품"), _art(3, "유암코 NPL 낙찰")]
    recs = {r.article_id: r for r in await lc.recommend_articles(arts)}
    assert recs["a1"].recommended and recs["a1"].reason == "Buy-out 피투자회사: 한빛정밀"
    assert recs["a3"].recommended and recs["a3"].reason == "유암코"
    assert not recs["a2"].recommended
    # The model is told which ones are on the list.
    assert "[관심: Buy-out 피투자회사: 한빛정밀]" in model.prompts[0]


async def test_watchlist_articles_stay_beyond_the_count(monkeypatch):
    monkeypatch.setattr(watchlist, "load", lambda: WATCH)
    _install(monkeypatch, _Model(first=lambda t: 3))
    arts = [_art(i, f"한빛정밀 소식 {i}") for i in range(4)] + [_art(10 + i, f"일반 기사 {i}") for i in range(6)]
    recs = await lc.recommend_articles(arts, max_count=3)
    picked = [r.article_id for r in recs if r.recommended]
    assert picked == ["a0", "a1", "a2", "a3"]           # all four kept; nothing else fits


async def test_ones_fill_a_set_count_but_not_an_open_one(monkeypatch):
    monkeypatch.setattr(watchlist, "load", lambda: None)
    score = lambda t: 2 if "중요" in t else 1          # noqa: E731
    _install(monkeypatch, _Model(first=score))
    arts = [_art(i, f"{'중요' if i < 3 else '보통'} 기사 {i}") for i in range(10)]
    open_count = [r.article_id for r in await lc.recommend_articles(arts) if r.recommended]
    assert open_count == ["a0", "a1", "a2"]
    with_count = [r.article_id for r in await lc.recommend_articles(arts, max_count=6) if r.recommended]
    assert with_count == ["a0", "a1", "a2", "a3", "a4", "a5"]


async def test_restructuring_words_get_a_second_look(monkeypatch):
    monkeypatch.setattr(watchlist, "load", lambda: None)
    model = _install(monkeypatch, _Model(first=lambda t: 0,
                                         again=lambda t: 2 if "워크아웃" in t else 0))
    arts = [_art(1, "중견 건설사 워크아웃 돌입"), _art(2, "제약사 회생 신청 기각"), _art(3, "신제품 출시")]
    recs = {r.article_id: r for r in await lc.recommend_articles(arts)}
    assert recs["a1"].recommended and recs["a1"].reason == "모델:2"
    assert not recs["a2"].recommended and not recs["a3"].recommended
    second = [p for p in model.prompts if SECOND in p]
    assert len(second) == 1 and "워크아웃" in second[0] and "회생" in second[0]
    assert "신제품" not in second[0]                    # no restructuring word, no second look


async def test_second_look_is_capped_and_never_marks_failures(monkeypatch):
    monkeypatch.setattr(watchlist, "load", lambda: None)
    model = _install(monkeypatch, _Model(first=lambda t: 0, fail_again=True))
    arts = [_art(i, f"구조조정 기사 {i}") for i in range(lc.SECOND_LOOK_MAX + 15)]
    recs = await lc.recommend_articles(arts)
    asked = sum(len(re.findall(r"^\[\d+\]", p, re.M)) for p in model.prompts if SECOND in p)
    assert asked == lc.SECOND_LOOK_MAX
    assert not any(r.failed or r.recommended for r in recs)


async def test_team_topic_words_join_the_second_look(monkeypatch):
    data = {**WATCH, "hints": {"sale_market": [{"terms": ["알루미늄 압연"], "must": [], "exclude": []}]}}
    monkeypatch.setattr(watchlist, "load", lambda: data)
    model = _install(monkeypatch, _Model(first=lambda t: 0, again=lambda t: 2))
    recs = {r.article_id: r for r in await lc.recommend_articles([_art(1, "알루미늄 압연 업황 반등")])}
    assert recs["a1"].recommended and any(SECOND in p for p in model.prompts)


def test_the_prompt_asks_for_recall():
    from app.services.prompts import recommend_system_prompt
    text = recommend_system_prompt()
    assert "빠뜨리는 것이 하나 더 고르는 것보다 나쁩니다" in text and "1 = 관련은 있음" in text
