"""Replay saved runs under different model settings and score them against
what a person finally confirmed.

    python tools/eval_llm.py recommend --model claude-haiku-4-5
    python tools/eval_llm.py classify --effort low --body-chars 800
    python tools/eval_llm.py classify                 # current settings

Every clipping run saves the model's input and output, and every confirmation
in the UI saves the human answer (data/eval, kept EVAL_KEEP_DAYS days). This
script answers "would the cheaper setting have given the same result?" before
the setting is changed for real. It calls the API, so it costs tokens — the
total is printed at the end.
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import settings                                    # noqa: E402
from app.models.schemas import ArticleInfo, ArticleWithContent     # noqa: E402
from app.services import learned, llm_classifier as lc, llm_usage  # noqa: E402


def _prf(chosen: set, truth: set) -> tuple[float, float]:
    hit = len(chosen & truth)
    return (hit / len(chosen) if chosen else 0.0, hit / len(truth) if truth else 0.0)


async def eval_recommend(limit: int) -> None:
    pairs = list(learned._pairs("recommend", "select_final", "selected"))[:limit]
    if not pairs:
        print("비교할 기록이 없습니다 (추천 기록과 사람의 최종 선택이 모두 있어야 합니다).")
        return
    print(f"{'저장 시각':<20}{'기사':>5}{'사람':>5} | {'기존 정밀/재현':>16} | {'이번 정밀/재현':>16}")
    tot = [0.0, 0.0, 0.0, 0.0]
    for rec, label in pairs:
        arts = [ArticleInfo(id=a["id"], title=a["title"], url="", category="",
                            subcategory=a.get("section", ""), summary=a.get("summary", ""))
                for a in rec["articles"]]
        truth = set(label["selected"]) & {a.id for a in arts}
        recs = await lc.recommend_articles(arts, max_count=rec.get("max_count"))
        now = {r.article_id for r in recs if r.recommended and not r.failed}
        bp, br = _prf(set(rec.get("picked", [])), truth)
        np_, nr = _prf(now, truth)
        for i, v in enumerate((bp, br, np_, nr)):
            tot[i] += v
        print(f"{rec['saved_at'][:19]:<20}{len(arts):>5}{len(truth):>5} | "
              f"{bp:>7.0%} /{br:>6.0%} | {np_:>7.0%} /{nr:>6.0%}")
    n = len(pairs)
    print(f"{'평균':<30} | {tot[0]/n:>7.0%} /{tot[1]/n:>6.0%} | {tot[2]/n:>7.0%} /{tot[3]/n:>6.0%}")
    print("재현율 = 사람이 고른 기사 중 AI도 고른 비율 (놓침이 적을수록 높음)")


async def eval_classify(limit: int) -> None:
    pairs = list(learned._pairs("classify", "index_final", "placement"))[:limit]
    if not pairs:
        print("비교할 기록이 없습니다 (분류 기록과 사람이 확정한 목차가 모두 있어야 합니다).")
        return
    print(f"{'저장 시각':<20}{'기사':>5} | {'기존 일치':>9} | {'이번 일치':>9}")
    base_hit = now_hit = total = 0
    paths = learned.placement_to_code()
    for rec, label in pairs:
        truth = {aid: paths.get(path)
                 for aid, path in label["placement"].items()}
        truth = {k: v for k, v in truth.items() if v}
        arts = [ArticleWithContent(
            info=ArticleInfo(id=a["id"], title=a["title"], url="", category="",
                             subcategory=a.get("section", "")),
            content=a.get("content", "")) for a in rec["articles"] if a["id"] in truth]
        if not arts:
            continue
        captured: dict = {}
        orig = lc._save_eval
        lc._save_eval = lambda stage, payload: captured.update(payload)
        try:
            await lc.classify_articles(arts)
        finally:
            lc._save_eval = orig
        now = captured.get("placement", {})
        b = sum(rec.get("placement", {}).get(a.info.id) == truth[a.info.id] for a in arts)
        m = sum(now.get(a.info.id) == truth[a.info.id] for a in arts)
        base_hit += b; now_hit += m; total += len(arts)
        print(f"{rec['saved_at'][:19]:<20}{len(arts):>5} | {b/len(arts):>8.0%} | {m/len(arts):>8.0%}")
    if total:
        print(f"{'합계':<25} | {base_hit/total:>8.0%} | {now_hit/total:>8.0%}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("stage", choices=["recommend", "classify"])
    ap.add_argument("--model", help="이 모델로 재실행 (recommend: RECOMMEND_MODEL, classify: CLAUDE_MODEL)")
    ap.add_argument("--effort", help="classify 추론 깊이: low | medium | high")
    ap.add_argument("--body-chars", type=int, help="classify에 보내는 본문 글자 수")
    ap.add_argument("--limit", type=int, default=5, help="최근 몇 회차를 볼지 (기본 5)")
    args = ap.parse_args()

    if not settings.ANTHROPIC_API_KEY:
        print("ANTHROPIC_API_KEY가 설정되어 있지 않습니다.")
        return 1
    if args.model:
        if args.stage == "recommend":
            settings.RECOMMEND_MODEL = args.model
        else:
            settings.CLAUDE_MODEL = args.model
    if args.effort:
        settings.CLASSIFY_EFFORT = args.effort
    if args.body_chars:
        settings.CLASSIFY_BODY_CHARS = args.body_chars
    settings.LEARN_FROM_EDITS = 0          # the examples ARE the answer key
    if args.stage == "recommend":
        lc._save_eval = lambda *a, **k: None   # replays must not become records

    usage = llm_usage.start_run(0)
    asyncio.run(eval_recommend(args.limit) if args.stage == "recommend"
                else eval_classify(args.limit))
    s = usage.summary()
    print(f"\n이번 평가 사용량: {s['total_tokens']:,} 토큰 · 약 ${s['cost_usd_estimate']:.3f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
