"""A rehearsal for a new Claude version before runs start using it.

It gets the same requests a real run sends. First six made-up articles whose
answer is not in doubt, which shows that the version takes this program's
request format and follows its instructions. Then the articles of the latest
selection a person confirmed, which shows whether it would have missed what
that person kept. Nothing is recorded, and the run's token count is untouched.
"""
from __future__ import annotations

from app.models.schemas import ArticleInfo, ArticleWithContent
from app.services import llm_usage
from app.utils.logging import get_logger

logger = get_logger(__name__)

# (id, title, section, text). The companies are made up.
KEEP = (
    ("keep1", "누리해운, 법원에 기업회생절차 개시 신청", "Deal - M&A",
     "누리해운이 유동성 위기를 넘기지 못하고 법원에 회생절차 개시를 신청했다. "
     "채권단은 출자전환을 포함한 채무조정안을 검토하고 있다."),
    ("keep2", "다온캐피탈, 2000억 규모 부실채권(NPL) 매각 입찰", "Finance - 2금융",
     "다온캐피탈이 원리금 2000억원 규모의 부실채권 풀을 공개 매각한다. "
     "NPL 전업 투자사 다섯 곳이 입찰 참가 의향을 밝혔다."),
    ("keep3", "해오름정밀 경영권 매각 본입찰에 사모펀드 세 곳 참여", "Deal - M&A",
     "자동차 부품사 해오름정밀의 경영권 매각 본입찰에 사모펀드 운용사 세 곳이 참여했다. "
     "매각 주관사는 이달 안에 우선협상대상자를 정할 계획이다."),
)
SKIP = (
    ("skip1", "새솔게임즈, 신작 모바일 게임 사전예약 100만명 돌파", "Industry - 테크",
     "새솔게임즈가 다음 달 내놓는 신작의 사전예약자가 100만명을 넘었다. "
     "회사는 출시 기념으로 캐릭터 상품을 나눠 주는 행사를 연다."),
    ("skip2", "라온패션, 겨울 신상품 팝업스토어 열어", "Industry - 리테일",
     "라온패션이 겨울 신상품을 소개하는 팝업스토어를 이번 주말까지 운영한다. "
     "방문객에게는 사은품을 준다."),
    ("skip3", "가온식품, 대학생 요리 경연대회 개최", "Industry - 리테일",
     "가온식품이 대학생 요리 경연대회를 열었다. 올해로 다섯 번째인 이 대회에는 "
     "서른 팀이 참가했고, 우승팀에는 장학금을 전달했다."),
)
MIN_CONFIRMED = 10      # a selection smaller than this says little about a model
MAX_MISSED = 1 / 3      # of the confirmed articles; no two versions agree on all of them
MAX_PICKED = 2          # times as many articles as before: it has stopped choosing


async def run(model: str, compare: bool = True) -> tuple[str, str]:
    """(why the version should not be used, what to say about it if it should).

    `compare` also replays the latest confirmed selection."""
    with llm_usage.aside() as used:
        problem = await _samples(model)
        note = ""
        if compare and not problem:
            problem, note = await _replay(model)
    spent = used.summary()
    logger.info(f"[모델] {model} 시험 {'실패: ' + problem if problem else '통과'} | "
                f"{spent['total_tokens']:,} 토큰 · 약 ${spent['cost_usd_estimate']:.2f}")
    return problem, note


async def _samples(model: str) -> str:
    from app.services import llm_classifier as lc

    articles = [ArticleInfo(id=i, title=title, url="", category="", subcategory=section, summary=text)
                for i, title, section, text in KEEP + SKIP]
    recs = await lc.recommend_articles(articles, model=model, rehearsal=True)
    if any(r.failed for r in recs):
        return "기사 추천 시험 요청이 실패함"
    picked = {r.article_id for r in recs if r.recommended}
    if not {k[0] for k in KEEP} <= picked or {s[0] for s in SKIP} <= picked:
        return "시험 기사를 제대로 고르지 못함"
    placed = await lc.classify_articles([ArticleWithContent(info=a, content=a.summary) for a in articles],
                                        model=model, rehearsal=True)
    if placed.is_fallback or placed.unclassified_count:
        return "목차 분류 시험 요청이 실패함"
    return ""


async def _replay(model: str) -> tuple[str, str]:
    """Triage the latest confirmed day again and compare with what was kept."""
    from app.services import eval_store, learned, llm_classifier as lc

    for rec, label in learned._pairs("recommend", "select_final", "selected"):
        kept = set(label["selected"]) & {a["id"] for a in rec["articles"]}
        if len(kept) >= MIN_CONFIRMED and not rec.get("failed"):
            break
    else:
        return "", ""                   # nothing to compare with yet
    recs = await lc.recommend_articles(eval_store.article_infos(rec), max_count=rec.get("max_count"),
                                       model=model, rehearsal=True)
    if any(r.failed for r in recs):
        return "지난번 기사로 한 시험 요청이 실패함", ""
    picked = {r.article_id for r in recs if r.recommended}
    before = set(rec["picked"])
    # The person may have added much of it by hand, so the version that made
    # the first proposal that day sets the bar too.
    if len(kept - picked) > max(len(kept) * MAX_MISSED, len(kept - before)):
        return f"지난번 확정 기사 {len(kept)}건 중 {len(kept - picked)}건을 놓침", ""
    if len(picked) > MAX_PICKED * max(len(kept), len(before)):
        return f"너무 많이 고름 (지난번 {len(before)}건, 이번 {len(picked)}건)", ""
    return "", f"지난번 확정 기사 {len(kept)}건 중 {len(kept & picked)}건 그대로 선택"
