# `callable | None` in the signatures below is only legal at runtime under
# Python 3.14's lazy annotations; the other service modules already opt in
# to postponed evaluation, and this one has to as well.
from __future__ import annotations

import asyncio
import json
import time
import anthropic

from app.config import settings
from app.models.schemas import (
    ArticleInfo, ArticleRecommendation, ArticleWithContent, ClassifiedOutput,
)
from app.services import claude_models, taxonomy
from app.services.llm_usage import TokenBudgetExceeded, tracker
from app.utils.logging import get_logger

logger = get_logger(__name__)

# The prompt texts live in app/services/prompts.py.
from app.services.prompts import (  # noqa: E402  (re-exported for callers/tests)
    CLASSIFY_OUTPUT_SPEC, CLASSIFY_STRICT_NOTES, CLASSIFY_SYSTEM_PROMPT,
    classification_taxonomy, classify_rules, recommend_system_prompt,
)


def _get_async_client() -> anthropic.AsyncAnthropic:
    return anthropic.AsyncAnthropic(api_key=settings.ANTHROPIC_API_KEY)


# How many triage batches may be in flight at once.
RECOMMEND_CONCURRENCY = 6
# Small batches on purpose: they run in parallel, and a failed one costs less.
RECOMMEND_BATCH_SIZE = 20
RECOMMEND_RETRY_WAIT = 2.0     # seconds before failed batches get their second try
# A list that got no usable answer is asked about again in pieces this small:
# when one article is the reason, the others still get theirs.
RECOMMEND_RETRY_SIZE = 5
CLASSIFY_RETRY_SIZE = 8
CLASSIFY_RETRY_WAIT = 2.0      # seconds before the second try, twice that before the third
# Second look: articles the first pass left out although their title or summary
# carries one of these words are judged once more, on their own, with the
# instruction that missing one is worse than picking one too many.
SECOND_LOOK_CORE = (
    "회생", "법정관리", "워크아웃", "파산", "부도", "부실", "구조조정", "NPL", "부실채권",
    "연체율", "기촉법", "채무자회생", "도산", "출자전환", "채권단", "자율협약", "경영정상화",
    "PF", "브릿지론", "책임준공", "캠코", "자산관리공사", "구조혁신펀드", "기업구조혁신",
    "등급 하향", "유동성 위기", "고정이하여신",
)
SECOND_LOOK_DEAL = (
    "경영권 매각", "매각 주관", "우선협상", "예비입찰", "본입찰", "원매자", "인수 후보",
    "인수전", "매물", "매각 추진", "투자금 회수", "엑시트", "블록딜", "구주매출",
)
SECOND_LOOK_MAX = 40

# Optional request features a model or SDK may not take (effort, structured
# output). Learned per model at the first rejection, so one refusal doesn't
# cost every later call a failed round trip.
_UNSUPPORTED: dict[str, set[str]] = {}


def _learned(kind: str, toc: taxonomy.Toc | None = None) -> str:
    """Recent human corrections as prompt examples ("" when there are none)."""
    try:
        from app.services import learned
        return (learned.recommend_examples_block() if kind == "recommend"
                else learned.classify_examples_block(toc))
    except Exception as e:
        logger.debug(f"수정 사례 불러오기 실패: {e}")
        return ""


def _watchlist(toc: taxonomy.Toc | None = None) -> str:
    """The team's company watchlist as a prompt section (says so when empty)."""
    try:
        from app.services import watchlist
        return watchlist.prompt_block(toc)
    except Exception as e:      # advisory: a damaged file must not stop a run
        logger.warning(f"관심 목록 불러오기 실패: {e}")
        return ""


def _cached_system(text: str) -> list[dict]:
    """One system block marked for the prompt cache. Below the model's minimum
    cacheable length the mark is simply ignored."""
    return [{"type": "text", "text": text, "cache_control": {"type": "ephemeral"}}]


def _text_of(response) -> str:
    """The answer in a reply, its last text block. "" when the model gave none:
    it declined, was cut off, or could not keep to the format (billed anyway)."""
    stop = getattr(response, "stop_reason", None)
    if stop in ("refusal", "schema_enforcement_failed", "max_tokens"):
        logger.warning(f"Claude 응답을 쓸 수 없음 | stop_reason={stop}")
        return ""
    texts = [b.text for b in getattr(response, "content", []) if getattr(b, "type", None) == "text"]
    return texts[-1] if texts else ""


def _request_kwargs(model: str, base: dict, effort: str | None, schema: dict | None) -> dict:
    kwargs = dict(base)
    skip = _UNSUPPORTED.get(model, set())
    oc: dict = {}
    if effort and "effort" not in skip:
        oc["effort"] = effort
    if schema and "format" not in skip:
        oc["format"] = {"type": "json_schema", "schema": schema}
    if oc:
        kwargs["output_config"] = oc
    return kwargs


async def _call_llm(client, stage: str, *, model: str, system, messages,
                    max_tokens: int, effort: str | None = None,
                    schema: dict | None = None):
    """One Messages call: budget check, a stand-in for a retired model, graceful
    feature fallback, usage record."""
    usage = tracker()
    usage.check_budget()
    model = claude_models.successor(model)
    while True:
        base = dict(model=model, max_tokens=max_tokens, system=system, messages=messages)
        kwargs = _request_kwargs(model, base, effort, schema)
        try:
            response = await client.messages.create(**kwargs)
            break
        except anthropic.NotFoundError:         # retired since the last daily look
            model = await claude_models.replace_retired(model)
            if not model:
                raise
        except (TypeError, anthropic.BadRequestError) as e:
            oc = kwargs.get("output_config")
            if not oc:
                raise
            msg = str(e).lower()
            drop = ("effort" if "effort" in oc and ("effort" in msg or "format" not in oc)
                    else "format")
            _UNSUPPORTED.setdefault(model, set()).add(drop)
            logger.warning(f"[{stage}] {model}: '{drop}' 미지원 — 빼고 재시도 | {str(e)[:120]}")
    usage.record(stage, model, getattr(response, "usage", None))
    return response


# --- Triage (title + summary) ------------------------------------------------
# The model returns only what it would keep, as {number, score, short reason}.
# It used to return an entry *and a reason* for every article, rejected ones
# included — output tokens cost five times input, and ~85% of that output
# described articles nobody would read about. Choosing the final N happens here
# in code, across all batches: per-batch quotas rounded small targets down to
# zero and capped a batch that happened to hold the day's best articles.
# The score comes last because a list whose items end in free text may stop
# after its first item.
_RECOMMEND_SCHEMA = {
    "type": "object",
    "properties": {"picks": {"type": "array", "items": {
        "type": "object",
        "properties": {"n": {"type": "integer"}, "r": {"type": "string"},
                       "s": {"type": "integer"}},
        "required": ["n", "r", "s"], "additionalProperties": False}}},
    "required": ["picks"], "additionalProperties": False,
}
_FAILED_REASON = "자동 추천 실패 - 수동 선택 필요"


def _recommend_prompt(numbered: list[tuple[int, ArticleInfo]], total: int,
                      max_count: int | None, flags: dict[str, str] | None = None,
                      second_look: bool = False) -> str:
    flags = flags or {}
    lines = "\n".join(
        f"[{n}] {a.title} | {a.subcategory} | {a.summary or '요약 없음'}"
        + (f" [관심: {flags[a.id]}]" if a.id in flags else "") for n, a in numbered)
    target = ""
    if max_count:
        target = (f"\n참고: 전체 {total}건 중 약 {max_count}건을 최종으로 씁니다. 개수는 프로그램이 "
                  "점수 순으로 맞추니, 몇 건을 고를지 신경 쓰지 말고 점수만 정확히 매기세요.")
    if second_look:
        head = ("아래 기사는 1차 선별에서 빠졌지만 유암코 업무와 닿는 말이 들어 있습니다.\n"
                "놓치면 안 되는 기사가 섞여 있을 수 있으니 한 건씩 다시 보고 점수를 매겨 주세요.")
    else:
        head = "아래 기사 중 유암코 업무에 쓸 기사를 골라 점수를 매겨 주세요."
    return f"""{head}
3 = 반드시 포함, 2 = 포함 권장, 1 = 관련은 있음(개수를 채울 때 씀). 그보다 낮은 기사는 출력하지 마세요.
2와 1 사이에서 애매하면 2를 주세요. 빠뜨리는 것이 하나 더 고르는 것보다 나쁩니다.{target}

기사 목록:
{lines}

JSON으로만 답하세요: {{"picks":[{{"n":기사번호,"r":"이유 20자 이내","s":점수}}]}}"""


def _parse_picks(text: str, numbered: list[tuple[int, ArticleInfo]]) -> dict[str, tuple[int, str]] | None:
    """{article_id: (score 1-3, reason)} or None if the reply can't be read."""
    raw = _extract_json(text)
    if not raw:
        return None
    try:
        picks = json.loads(raw).get("picks")
    except (json.JSONDecodeError, AttributeError):
        return None
    if not isinstance(picks, list):
        return None
    by_n = dict(numbered)
    out: dict[str, tuple[int, str]] = {}
    for p in picks:
        try:
            a = by_n.get(int(p["n"]))
            score = int(p.get("s", 2))
        except (KeyError, TypeError, ValueError):
            continue
        if a is not None and score >= 1:
            out[a.id] = (min(score, 3), str(p.get("r", ""))[:60])
    return out


def _second_look_terms() -> tuple[tuple[str, ...], tuple[str, ...]]:
    """(restructuring words, deal words), the team's own topic search words added."""
    core, deal = list(SECOND_LOOK_CORE), list(SECOND_LOOK_DEAL)
    try:
        from app.services import watchlist
        data = watchlist.load() or {}
        for kind, groups in (data.get("hints") or {}).items():
            for h in groups:
                (deal if kind == "sale_market" else core).extend(t for t in h.get("terms", []) if len(t) >= 2)
    except Exception as e:      # advisory only
        logger.debug(f"검색어 불러오기 실패: {e}")
    return tuple(dict.fromkeys(core)), tuple(dict.fromkeys(deal))


def _second_look(articles: list[ArticleInfo], scores: dict[str, tuple[int, str]],
                 skip: set[str]) -> list[ArticleInfo]:
    """Articles the first pass dropped (or only put in reserve) whose text has
    a word that usually means UAMCO cares — restructuring words first."""
    core, deal = _second_look_terms()
    ranked = []
    for i, a in enumerate(articles):
        if a.id in skip or scores.get(a.id, (0, ""))[0] >= 2:
            continue
        text = f"{a.title} {a.summary or ''}"
        if any(w in text for w in core):
            ranked.append((0, i, a))
        elif any(w in text for w in deal):
            ranked.append((1, i, a))
    ranked.sort()
    return [a for _, _, a in ranked[:SECOND_LOOK_MAX]]


def _choose(articles: list[ArticleInfo], scores: dict[str, tuple[int, str]],
            locked: dict[str, tuple[int, str]], max_count: int | None) -> list[str]:
    """The final picks, best first. Locked ones (UAMCO and listed companies)
    are always in. Without a count: everything scored 2 or 3. With one: the
    best up to about that many — topped up with the 1s when short."""
    order = {a.id: i for i, a in enumerate(articles)}
    merged = dict(scores)
    for aid, (score, reason) in locked.items():
        if merged.get(aid, (0, ""))[0] < score:
            merged[aid] = (score, reason)
    rank = sorted(merged, key=lambda aid: (aid not in locked, -merged[aid][0], order[aid]))
    if not max_count:
        return [aid for aid in rank if aid in locked or merged[aid][0] >= 2]
    chosen = [aid for aid in rank if aid in locked]
    for aid in rank:
        if len(chosen) >= max_count:
            break
        if aid not in locked:
            chosen.append(aid)
    return chosen


async def _run_batch_api(client, model: str, requests: list[dict],
                         timeout: float = 2400, poll: float = 20) -> dict[str, object] | None:
    """Run requests through the Message Batches API (half price, not instant).

    Returns {custom_id: message}, or None if the batch could not be used —
    the caller then makes the calls directly, so cost is the only thing lost.
    """
    try:
        batch = await client.messages.batches.create(requests=requests)
        logger.info(f"[배치] 생성 | id={batch.id} | 요청 {len(requests)}건")
        waited = 0.0
        while batch.processing_status != "ended":
            if waited >= timeout:
                logger.warning(f"[배치] {timeout:.0f}초 안에 끝나지 않음 — 직접 호출로 전환")
                return None
            await asyncio.sleep(poll)
            waited += poll
            batch = await client.messages.batches.retrieve(batch.id)
        out: dict[str, object] = {}
        results = await client.messages.batches.results(batch.id)
        async for item in results:
            if getattr(item.result, "type", "") == "succeeded":
                out[item.custom_id] = item.result.message
        logger.info(f"[배치] 완료 | 성공 {len(out)}/{len(requests)} | 대기 {waited:.0f}초")
        return out
    except TokenBudgetExceeded:
        raise
    except Exception as e:
        logger.warning(f"[배치] 사용 불가 — 직접 호출로 전환 | {type(e).__name__}: {str(e)[:150]}")
        return None


async def recommend_articles(
    articles: list[ArticleInfo],
    max_count: int | None = None,
    on_step: callable | None = None,
    use_batch: bool = False,
    *,
    model: str | None = None,
    rehearsal: bool = False,
) -> list[ArticleRecommendation]:
    """Pick the articles worth clipping.

    Recall comes first: an article that names UAMCO or a company on the team's
    watchlist is always kept; the model scores the rest 3/2/1; articles it
    passed over that still carry restructuring or deal words get a second,
    separate look. The final count is chosen here, across all batches.

    Args:
        articles: Articles to evaluate.
        max_count: If given, keep about this many (best scores first; the
            watchlist articles are kept even beyond it).
        on_step: Called as (done, total, message) as batches complete.
        use_batch: Send through the Batches API (unattended runs only).
        model: Use this one instead of the one in the settings.
        rehearsal: A replay to judge a model by. It leaves no record, and gets
            no examples of past corrections, since those are the answers.
    """
    if not articles:
        return []

    client = _get_async_client()
    model = model or claude_models.triage()
    numbered_all = list(enumerate(articles, start=1))
    size = RECOMMEND_BATCH_SIZE
    batches = [numbered_all[i:i + size] for i in range(0, len(numbered_all), size)]
    total_batches = len(batches)
    started = time.monotonic()
    toc = taxonomy.current()
    try:
        from app.services import watchlist
        locked = watchlist.must_picks(articles)
    except Exception as e:      # the model still reads the list; never stop a run for this
        logger.warning(f"관심 목록 대조 실패: {e}")
        locked = {}
    flags = {aid: reason for aid, (_, reason) in locked.items()}
    system = _cached_system(recommend_system_prompt(toc) + _watchlist(toc)
                            + ("" if rehearsal else _learned("recommend")))
    base = lambda nb, second=False: dict(   # noqa: E731
        model=model, max_tokens=4096, system=system,
        messages=[{"role": "user", "content": _recommend_prompt(
            nb, len(articles), max_count, flags, second_look=second)}])

    scores: dict[str, tuple[int, str]] = {}
    failed_batches: list[tuple[int, list]] = []

    def absorb(batch_no, nb, text: str | None, second: bool = False) -> None:
        picks = _parse_picks(text, nb) if text is not None else None
        if picks is None:
            logger.warning(f"Recommend batch {batch_no}/{total_batches}: 응답 해석 실패")
            if not second:      # a failed second look just leaves the first verdict
                failed_batches.append((batch_no, nb))
            return
        for aid, pick in picks.items():         # a second look only ever raises a score
            if pick[0] > scores.get(aid, (0, ""))[0]:
                scores[aid] = pick

    if on_step:
        on_step(0, total_batches,
                f"{len(articles)}개 기사를 {total_batches}개 묶음으로 나눠 분석 중")

    pending = list(enumerate(batches, start=1))
    if use_batch and settings.LLM_USE_BATCH:
        tracker().check_budget()
        requests = [{"custom_id": f"b{no}",
                     "params": _request_kwargs(model, base(nb), "low", _RECOMMEND_SCHEMA)}
                    for no, nb in pending]
        done = await _run_batch_api(client, model, requests)
        if done is not None:
            still = []
            for no, nb in pending:
                msg = done.get(f"b{no}")
                if msg is None:
                    still.append((no, nb))      # failed inside the batch: call directly
                    continue
                tracker().record("recommend", model, getattr(msg, "usage", None), batch=True)
                absorb(no, nb, _text_of(msg))
            pending = still

    sem = asyncio.Semaphore(RECOMMEND_CONCURRENCY)
    done_count = total_batches - len(pending)

    async def run_live(batch_no: int | str, nb, second: bool = False, counted: bool = True) -> None:
        nonlocal done_count
        async with sem:
            t0 = time.monotonic()
            try:
                response = await _call_llm(client, "recommend", effort="low",
                                           schema=_RECOMMEND_SCHEMA, **base(nb, second))
                absorb(batch_no, nb, _text_of(response), second)
                logger.info(f"Recommend {'다시 보기 ' if second else ''}batch {batch_no}/{total_batches} "
                            f"({time.monotonic() - t0:.1f}s)")
            except TokenBudgetExceeded:
                raise
            except Exception as e:
                logger.error(f"Recommend batch {batch_no}/{total_batches} failed: {e}", exc_info=True)
                if not second:
                    failed_batches.append((batch_no, nb))
        if counted and not second:
            done_count += 1
            if on_step:
                on_step(done_count, total_batches, f"{done_count}/{total_batches}번째 묶음 완료")

    await asyncio.gather(*(run_live(no, nb) for no, nb in pending))
    if failed_batches:
        # One more try, in smaller pieces — neither a transient error nor one
        # awkward article should leave twenty for someone to sort by hand.
        retry, failed_batches[:] = list(failed_batches), []
        logger.info(f"Recommend: 실패한 묶음 {len(retry)}개를 {RECOMMEND_RETRY_SIZE}건씩 재시도")
        if on_step:
            on_step(total_batches, total_batches, f"실패한 묶음 {len(retry)}개 다시 시도 중")
        await asyncio.sleep(RECOMMEND_RETRY_WAIT)
        await asyncio.gather(*(run_live(f"{no}-{i // RECOMMEND_RETRY_SIZE + 1}",
                                        nb[i:i + RECOMMEND_RETRY_SIZE], counted=False)
                               for no, nb in retry for i in range(0, len(nb), RECOMMEND_RETRY_SIZE)))
    failed_ids = {a.id for _, nb in failed_batches for _, a in nb}

    # Second look at what the first pass passed over.
    again = _second_look(articles, scores, skip=failed_ids | set(locked))
    rescued: set[str] = set()
    if again:
        if on_step:
            on_step(total_batches, total_batches, f"빠진 기사 {len(again)}개 다시 보는 중")
        before = {aid: v[0] for aid, v in scores.items()}
        again_ids = {a.id for a in again}
        numbered_again = [(n, a) for n, a in numbered_all if a.id in again_ids]
        groups = [numbered_again[i:i + size] for i in range(0, len(numbered_again), size)]
        await asyncio.gather(*(run_live(f"R{i}", nb, second=True)
                               for i, nb in enumerate(groups, start=1)))
        rescued = {a.id for a in again
                   if scores.get(a.id, (0, ""))[0] >= 2 and before.get(a.id, 0) < 2}
        logger.info(f"Recommend 다시 보기: {len(again)}개 중 {len(rescued)}개 추가")

    chosen = _choose(articles, {k: v for k, v in scores.items() if k not in failed_ids},
                     {k: v for k, v in locked.items() if k not in failed_ids}, max_count)
    chosen_set = set(chosen)
    reason_of = {**scores, **{k: v for k, v in locked.items()
                              if v[0] >= scores.get(k, (0, ""))[0]}}

    recs = []
    for a in articles:
        if a.id in failed_ids:
            recs.append(ArticleRecommendation(article_id=a.id, recommended=True,
                                              reason=_FAILED_REASON, failed=True))
        else:
            recs.append(ArticleRecommendation(
                article_id=a.id, recommended=a.id in chosen_set,
                reason=reason_of[a.id][1] if a.id in chosen_set else ""))
    logger.info(
        f"Recommend done: {len(chosen_set)}/{len(articles)} picked "
        f"(관심 목록 {len(set(locked) & chosen_set)}, 다시 보기 {len(rescued & chosen_set)}), "
        f"{len(failed_ids)} failed, {total_batches} batches in {time.monotonic() - started:.1f}s"
    )
    if not rehearsal:
        _save_eval("recommend", {
            "model": claude_models.successor(model), "max_count": max_count,
            "taxonomy": taxonomy.VERSION,
            "industries": [i.code for i in toc.industries],
            "articles": [{"id": a.id, "title": a.title, "section": a.subcategory,
                          "summary": a.summary} for a in articles],
            "picked": sorted(chosen_set), "scores": {k: v[0] for k, v in scores.items()},
            "locked": sorted(locked), "rescued": sorted(rescued),
            "failed": sorted(failed_ids),
        })
    return recs


def _save_eval(stage: str, payload: dict) -> None:
    try:
        from app.services import eval_store
        eval_store.save(stage, payload)
    except Exception as e:   # the record is a by-product; never fail a run for it
        logger.debug(f"eval 기록 실패: {e}")


# --- Classification -----------------------------------------------------------
# Request layout, stable part first so a retry reads it from the prompt cache
# at a tenth of the input price:
#   system  = role + taxonomy and rules + watchlist + review edits   [cached]
#   user[0] = the articles            (identical across retries)    [cached]
#   user[1] = mode notes + output spec (differs for a re-classification)
# The reply is one small object per article: number, taxonomy code, tier.
# The headings themselves live in app/services/taxonomy.py; which industries
# have one is a setting, so the schema is built from the table a run uses.
def _classify_schema(toc: taxonomy.Toc) -> dict:
    return {
        "type": "object",
        "properties": {"items": {"type": "array", "items": {
            "type": "object",
            "properties": {"n": {"type": "integer"},
                           "c": {"type": "string", "enum": list(toc.codes)},
                           "t": {"type": "integer"}},
            "required": ["n", "c", "t"], "additionalProperties": False}}},
        "required": ["items"], "additionalProperties": False,
    }


_OUTPUT_SPEC = CLASSIFY_OUTPUT_SPEC
_STRICT_NOTES = CLASSIFY_STRICT_NOTES


def _build_tree(items: list, id_by_n: dict[int, str], toc: taxonomy.Toc
                ) -> tuple[ClassifiedOutput, dict[str, int], dict[str, str]]:
    """Pour the compact reply into the table of contents.

    Returns (output, tiers, codes), the last two keyed by article id for the
    articles the reply placed. Within a heading the more important come first
    (the model's own order breaks ties); article_order follows the contents.
    """
    tree = toc.empty_tree()
    slot = toc.slots(tree)
    tiers: dict[str, int] = {}
    codes: dict[str, str] = {}
    for it in items:
        try:
            aid = id_by_n.get(int(it["n"]))
            code = str(it["c"]).strip()
            tier = max(1, min(4, int(it.get("t", 3))))
        except (KeyError, TypeError, ValueError):
            continue
        if aid is None or code not in slot or aid in codes:
            continue
        codes[aid] = code
        tiers[aid] = tier
        slot[code].append(aid)
    for ids in slot.values():
        ids.sort(key=lambda aid: tiers[aid])
    return ClassifiedOutput(categories=tree, article_order=toc.order(slot)), tiers, codes


def _park(result: ClassifiedOutput, ids: list[str], toc: taxonomy.Toc) -> None:
    """File articles nobody placed under the fallback heading, at its end."""
    if not ids:
        return
    slot = toc.slots(result.categories)
    slot[taxonomy.FALLBACK_CODE].extend(ids)
    result.article_order = toc.order(slot)


def _items_of(response) -> list:
    """The entries of a classification reply; [] when there are none to read."""
    text = _text_of(response)
    raw = _extract_json(text)
    data = json.loads(raw) if raw else None
    items = data.get("items") if isinstance(data, dict) else None
    if not isinstance(items, list):
        logger.error(f"분류 응답을 읽지 못함 (첫 500자): {text[:500]}")
        return []
    return items


async def _classify_some(client, model: str, system, some: list, limit: int,
                         effort: str | None, schema: dict) -> list:
    """A small call for a few of the articles; [] when it fails."""
    text = "\n---\n".join(
        f"[{n}] 제목: {a.info.title}\n출처 섹션(참고용): {a.info.subcategory}\n본문:\n{a.content[:limit]}"
        for n, a in some)
    try:
        response = await _call_llm(
            client, "classify-missing", model=model, system=system,
            messages=[{"role": "user", "content": "기사들:\n" + text + "\n\n" + _OUTPUT_SPEC}],
            max_tokens=8192, effort=effort, schema=schema)
        wanted = {n for n, _ in some}
        got = [i for i in _items_of(response) if isinstance(i, dict) and i.get("n") in wanted]
        logger.info(f"Classification: {len(some)}건 중 {len(got)}건 추가 분류")
        return got
    except TokenBudgetExceeded:
        raise
    except Exception as e:
        logger.warning(f"기사 {len(some)}건 추가 분류 실패: {e}")
        return []


async def classify_articles(
    articles: list[ArticleWithContent],
    strict: bool = False,
    previous_issues: str = "",
    *,
    model: str | None = None,
    rehearsal: bool = False,
) -> ClassifiedOutput:
    """Sort articles into the table of contents.

    Args:
        articles: Articles with content to classify.
        strict: A user-requested re-classification: deeper reasoning, and
                `previous_issues` is passed along as what to look at again.
        model, rehearsal: As in recommend_articles().
    """
    if not articles:
        return ClassifiedOutput()
    toc = taxonomy.current()        # one table for the whole call
    if not settings.ANTHROPIC_API_KEY:
        logger.error("ANTHROPIC_API_KEY가 설정되지 않았습니다! .env 파일을 확인하세요.")
        return _fallback_classification(articles, reason="API 키 미설정", toc=toc)

    client = _get_async_client()
    model = model or claude_models.active()
    limit = max(200, settings.CLASSIFY_BODY_CHARS)
    numbered = list(enumerate(articles, start=1))
    id_by_n = {n: a.info.id for n, a in numbered}
    articles_text = "\n---\n".join(
        f"[{n}] 제목: {a.info.title}\n출처 섹션(참고용): {a.info.subcategory}\n본문:\n{a.content[:limit]}"
        for n, a in numbered)

    tail = ""
    if strict:
        tail += _STRICT_NOTES
        if previous_issues:
            tail += f"\n이전 분류에서 확인할 점:\n{previous_issues}\n"
    tail += "\n" + _OUTPUT_SPEC

    system = _cached_system(CLASSIFY_SYSTEM_PROMPT + "\n\n" + classify_rules(toc)
                            + _watchlist(toc) + ("" if rehearsal else _learned("classify", toc)))
    schema = _classify_schema(toc)
    messages = [{"role": "user", "content": [
        {"type": "text", "text": "기사들:\n" + articles_text, "cache_control": {"type": "ephemeral"}},
        {"type": "text", "text": tail},
    ]}]
    effort = "high" if strict else (settings.CLASSIFY_EFFORT or None)

    last_error, in_pieces = None, False
    for attempt in range(3):
        try:
            if attempt > 0:
                wait = CLASSIFY_RETRY_WAIT * attempt
                logger.info(f"Classification retry {attempt}/2, waiting {wait:g}s...")
                await asyncio.sleep(wait)

            if in_pieces:
                sem = asyncio.Semaphore(RECOMMEND_CONCURRENCY)

                async def piece(some: list) -> list:
                    async with sem:
                        return await _classify_some(client, model, system, some, limit, effort, schema)

                items = sum(await asyncio.gather(*(
                    piece(numbered[i:i + CLASSIFY_RETRY_SIZE])
                    for i in range(0, len(numbered), CLASSIFY_RETRY_SIZE))), [])
            else:
                response = await _call_llm(
                    client, "classify-strict" if strict else "classify", model=model,
                    system=system, messages=messages, max_tokens=16384,
                    effort=effort, schema=schema)
                items = _items_of(response)

            result, tiers, codes = _build_tree(items, id_by_n, toc)
            if not codes:
                last_error, in_pieces = "AI 응답에 분류 결과가 없습니다", True
                logger.error(f"분류 결과 0건 — {CLASSIFY_RETRY_SIZE}건씩 나눠 다시 시도")
                continue

            if len(codes) < len(articles):
                # Ask again for just the articles the model left out: a few
                # hundred tokens, instead of parking them under the fallback
                # heading or paying for the whole list a second time.
                missing = [(n, a) for n, a in numbered if a.info.id not in codes]
                extra = await _classify_some(client, model, system, missing, limit,
                                             effort, schema)
                if extra:
                    items = items + extra
                    result, tiers, codes = _build_tree(items, id_by_n, toc)

            unplaced = [a.info.id for a in articles if a.info.id not in codes]
            _park(result, unplaced, toc)
            result.unclassified_count = len(unplaced)
            result.is_fallback = False
            if unplaced:
                logger.warning(f"Classification: {len(unplaced)}건이 응답에서 빠져 "
                               f"'{toc.path_of(taxonomy.FALLBACK_CODE)}'로 들어갔습니다")
            # An empty heading is normal and never "fixed": forcing one article
            # into every heading made the model misfile on days with no such news.
            used = len(set(codes.values()))
            logger.info(f"분류 완료: {len(codes)}건을 {used}/{len(toc.codes)}개 항목에 배치")
            if not rehearsal:
                _save_eval("classify", {
                    "model": claude_models.successor(model), "strict": strict, "body_chars": limit,
                    "taxonomy": taxonomy.VERSION,
                    "industries": [i.code for i in toc.industries],
                    "articles": [{"id": a.info.id, "title": a.info.title,
                                  "section": a.info.subcategory, "content": a.content[:limit]}
                                 for a in articles],
                    "placement": codes, "tiers": tiers,
                })
            return result

        except TokenBudgetExceeded:
            raise
        except anthropic.AuthenticationError as e:
            logger.error(f"Anthropic API 인증 실패: {e}. API 키를 확인하세요.")
            return _fallback_classification(articles, reason=f"API 인증 실패: {e}", toc=toc)
        except anthropic.RateLimitError as e:
            logger.warning(f"Rate limit hit: {e}")
            last_error = f"Rate limit: {e}"
        except Exception as e:
            logger.error(f"LLM classification failed (attempt {attempt}): {e}", exc_info=True)
            last_error = str(e)

    return _fallback_classification(articles, reason=last_error or "Unknown error after 3 attempts",
                                    toc=toc)


def _fallback_classification(articles: list[ArticleWithContent], reason: str = "",
                             toc: taxonomy.Toc | None = None) -> ClassifiedOutput:
    """Every article under the fallback heading, with the reason recorded."""
    toc = toc or taxonomy.current()
    all_ids = [a.info.id for a in articles]
    logger.warning(f"Using FALLBACK classification for {len(all_ids)} articles. Reason: {reason}")
    result = ClassifiedOutput(categories=toc.empty_tree(), is_fallback=True,
                              fallback_reason=reason)
    _park(result, all_ids, toc)
    return result


def _extract_json(text: str) -> str | None:
    """Extract JSON from LLM response text. Tries multiple strategies."""
    import re

    # Strategy 1: ```json ... ``` blocks
    match = re.search(r'```(?:json)?\s*\n?(.*?)\n?```', text, re.DOTALL)
    if match:
        candidate = match.group(1).strip()
        try:
            json.loads(candidate)
            return candidate
        except json.JSONDecodeError:
            logger.debug("JSON in code block is invalid, trying other strategies")

    # Strategy 2: Find the outermost balanced { ... } using bracket counting
    start = text.find('{')
    if start != -1:
        depth = 0
        in_string = False
        escape_next = False
        for i in range(start, len(text)):
            c = text[i]
            if escape_next:
                escape_next = False
                continue
            if c == '\\' and in_string:
                escape_next = True
                continue
            if c == '"' and not escape_next:
                in_string = not in_string
                continue
            if in_string:
                continue
            if c == '{':
                depth += 1
            elif c == '}':
                depth -= 1
                if depth == 0:
                    candidate = text[start:i + 1]
                    try:
                        json.loads(candidate)
                        return candidate
                    except json.JSONDecodeError:
                        logger.debug(
                            f"Balanced braces found but invalid JSON at position {start}-{i}"
                        )
                        break

    # Strategy 3: Greedy regex fallback
    match = re.search(r'\{.*\}', text, re.DOTALL)
    if match:
        try:
            json.loads(match.group(0))
            return match.group(0)
        except json.JSONDecodeError:
            logger.debug("Greedy regex JSON extraction failed")

    return None
