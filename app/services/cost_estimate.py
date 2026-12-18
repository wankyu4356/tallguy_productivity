"""Roughly what clipping costs a day and a month, for the settings page.

A run makes two kinds of Claude calls (app/services/llm_classifier.py):

  triage     every crawled article as one line (title | section | summary of
             up to 200 characters), 20 to a call, plus a second look at up to
             40 articles the first pass left out
  classify   the picked articles with CLASSIFY_BODY_CHARS of body each, in one
             call whose prompt is written to the cache (1.25x input)

The system prompts are measured as they stand today (contents, watchlist,
learned examples); article sizes are typical ones. Once unattended runs have
left reports in the archive, their article counts replace the defaults and the
token volume is scaled to what those runs really used.

It is an estimate in a settings screen, not a bill: the Anthropic console is
the authority, and the exchange rate is a setting (COST_KRW_PER_USD).
"""
from __future__ import annotations

import json
import math
import re
import statistics
from dataclasses import dataclass
from pathlib import Path

from app.config import MODEL_CHOICES, settings
from app.services import llm_usage
from app.utils.logging import get_logger

logger = get_logger(__name__)

WORKDAYS_PER_MONTH = 21
DEFAULT_CRAWLED = 220          # a weekday run (Monday also reads the weekend)
DEFAULT_SELECTED = 45          # what the model keeps when no count is set
HISTORY_RUNS = 10

TRIAGE_BATCH = 20
SECOND_LOOK_SHARE = 0.15       # left-out articles that carry a second-look word
SECOND_LOOK_MAX = 40
TRIAGE_OUT_PER_CALL = 430      # picks with short reasons + brief thinking (effort low)
CLASSIFY_OUT_BASE = 1_500      # thinking at medium effort
CLASSIFY_OUT_PER_ARTICLE = 51  # one {"n","c","t"} entry + thinking about it
REQUEST_OVERHEAD = 150         # instructions around the article list
BODY_HANGUL_SHARE = 0.79       # Korean news copy: the rest is digits, latin, spaces

_HANGUL = re.compile(r"[\uac00-\ud7a3]")


def tokens(text: str) -> int:
    """Approximate tokens: Korean syllables cost about one token each, the rest
    (spaces, digits, latin, punctuation) about a third of one."""
    hangul = len(_HANGUL.findall(text))
    return round(1.1 * hangul + 0.35 * (len(text) - hangul))


def _tok(hangul: float, other: float) -> float:
    return 1.1 * hangul + 0.35 * other


@dataclass(frozen=True)
class Shape:
    """Token sizes of the pieces a run is built from."""
    triage_system: int
    classify_system: int
    line: float                # one article in the triage list
    article: float             # one article in classification


def shape() -> Shape:
    triage_sys, classify_sys = 1_900, 5_000          # if the prompts can't be built
    try:
        from app.services import llm_classifier as lc
        from app.services import taxonomy
        from app.services.prompts import (CLASSIFY_SYSTEM_PROMPT, classify_rules,
                                          recommend_system_prompt)
        toc = taxonomy.current()
        triage_sys = tokens(recommend_system_prompt(toc) + lc._watchlist(toc) + lc._learned("recommend"))
        classify_sys = tokens(CLASSIFY_SYSTEM_PROMPT + classify_rules(toc) + lc._watchlist(toc)
                              + lc._learned("classify", toc) + lc._OUTPUT_SPEC) + 300   # + schema
    except Exception as e:      # an estimate must never break the settings page
        logger.debug(f"[비용] 프롬프트 크기 측정 실패, 기본값 사용 | {e}")
    body = max(200, settings.CLASSIFY_BODY_CHARS)
    # "[n] 제목(38자) | 섹션 | 요약(190자)" and "[n] 제목: … 출처 섹션(참고용): … 본문: …"
    line = _tok(186, 62)
    article = _tok(56 + body * BODY_HANGUL_SHARE, 23 + body * (1 - BODY_HANGUL_SHARE))
    return Shape(triage_sys, classify_sys, line, article)


@dataclass(frozen=True)
class Volume:
    crawled: int
    selected: int
    runs: int = 0              # archived runs the numbers come from (0 = defaults)
    scale_in: float = 1.0
    scale_out: float = 1.0


@dataclass(frozen=True)
class Tokens:
    triage_in: float
    triage_out: float
    classify_in: float         # written to the cache: billed at 1.25x input
    classify_out: float

    @property
    def input(self) -> float:
        return self.triage_in + self.classify_in

    @property
    def output(self) -> float:
        return self.triage_out + self.classify_out


def run_tokens(crawled: int, selected: int, s: Shape | None = None) -> Tokens:
    s = s or shape()
    crawled, selected = max(0, crawled), max(0, min(selected, crawled or selected))
    second = min(SECOND_LOOK_MAX, round(SECOND_LOOK_SHARE * max(0, crawled - selected)))
    calls = math.ceil(crawled / TRIAGE_BATCH) + math.ceil(second / TRIAGE_BATCH)
    triage_in = calls * (s.triage_system + REQUEST_OVERHEAD) + (crawled + second) * s.line
    triage_out = calls * TRIAGE_OUT_PER_CALL
    classify_in = (s.classify_system + REQUEST_OVERHEAD + selected * s.article) if selected else 0
    classify_out = (CLASSIFY_OUT_BASE + selected * CLASSIFY_OUT_PER_ARTICLE) if selected else 0
    return Tokens(triage_in, triage_out, classify_in, classify_out)


# --- what past runs really used ------------------------------------------------

def _reports(limit: int = HISTORY_RUNS) -> list[dict]:
    root = Path(settings.ARCHIVE_DIR)
    if not root.is_dir():
        return []
    found = []
    for path in sorted(root.glob("*/run_report.json"), reverse=True):
        try:
            rep = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        counts, usage = rep.get("counts") or {}, rep.get("usage") or {}
        if counts.get("crawled") and counts.get("selected") and usage.get("total_tokens"):
            found.append(rep)
        if len(found) >= limit:
            break
    return found


def _actual(rep: dict) -> tuple[float, float]:
    tin = tout = 0.0
    for name, st in (rep["usage"].get("stages") or {}).items():
        if name.startswith(("recommend", "classify")):
            tin += st.get("input", 0) + st.get("cache_read", 0) + st.get("cache_write", 0)
            tout += st.get("output", 0)
    return tin, tout


def volume(count: int | None = None) -> Volume:
    """Typical article counts and how far real runs strayed from the estimate.
    `count` is the chosen number of picks (None or 0 = the model decides)."""
    reps = _reports()
    if not reps:
        return Volume(DEFAULT_CRAWLED, count or DEFAULT_SELECTED)
    crawled = round(statistics.median(r["counts"]["crawled"] for r in reps))
    selected = round(statistics.median(r["counts"]["selected"] for r in reps))
    s = shape()
    rin, rout = [], []
    for r in reps:
        est = run_tokens(r["counts"]["crawled"], r["counts"]["selected"], s)
        tin, tout = _actual(r)
        if tin and est.input:
            rin.append(tin / est.input)
        if tout and est.output:
            rout.append(tout / est.output)
    clamp = lambda x: min(4.0, max(0.25, x))      # noqa: E731 - one damaged report can't skew it
    return Volume(crawled, count or selected, len(reps),
                  clamp(statistics.median(rin)) if rin else 1.0,
                  clamp(statistics.median(rout)) if rout else 1.0)


# --- money -------------------------------------------------------------------------

def run_usd(model: str, v: Volume, s: Shape | None = None) -> float | None:
    """One run in USD with `model` doing both steps (None if its price is unknown)."""
    main = llm_usage.price(model)
    triage = llm_usage.price(settings.RECOMMEND_MODEL or model)
    if not main or not triage:
        return None
    t = run_tokens(v.crawled, v.selected, s)
    batch = 0.5 if settings.LLM_USE_BATCH else 1.0
    usd = batch * (t.triage_in * v.scale_in * triage[0] + t.triage_out * v.scale_out * triage[1])
    usd += t.classify_in * v.scale_in * main[0] * 1.25 + t.classify_out * v.scale_out * main[1]
    return usd / 1e6


def won(krw: float) -> str:
    if krw < 10:
        return "10원 미만"
    if krw < 1_000:
        return f"약 {round(krw, -1):,.0f}원"
    if krw < 10_000:
        return f"약 {round(krw, -2):,.0f}원"
    man = round(krw / 10_000, 1)
    return f"약 {man:g}만원"


def _priced(model: str, name: str, v: Volume, s: Shape) -> dict:
    usd = run_usd(model, v, s)
    if usd is None:
        return {"id": model, "name": name, "known": False, "text": "단가 정보 없음"}
    rate = settings.COST_KRW_PER_USD
    day, month = usd * rate, usd * rate * WORKDAYS_PER_MONTH
    return {
        "id": model, "name": name, "known": True,
        "run_usd": round(usd, 4), "month_usd": round(usd * WORKDAYS_PER_MONTH, 2),
        "day_krw": round(day), "month_krw": round(month),
        "day": won(day), "month": won(month),
        "text": f"하루 {won(day)} · 한 달 {won(month)}",
    }


def overview(count: int | None = None, model: str | None = None) -> dict:
    """Estimates for every model on offer, plus the chosen one, for `count` picks
    (None = the saved setting, 0 = the model decides)."""
    if count is None:
        count = settings.AUTO_MAX_COUNT
    v, s = volume(count or None), shape()
    names = {mid: label for mid, label, _ in MODEL_CHOICES}
    chosen = model or settings.CLAUDE_MODEL
    models = {mid: _priced(mid, label, v, s) for mid, label, _ in MODEL_CHOICES}
    current = models.get(chosen) or _priced(chosen, names.get(chosen, chosen), v, s)
    basis = (f"최근 자동 실행 {v.runs}회 기준" if v.runs else "보통 하루 기준")
    return {
        "crawled": v.crawled, "selected": v.selected, "fixed_count": bool(count),
        "runs": v.runs, "workdays": WORKDAYS_PER_MONTH,
        "krw_per_usd": settings.COST_KRW_PER_USD, "batch": settings.LLM_USE_BATCH,
        "basis": f"{basis} · 기사 {v.crawled}건 읽고 {v.selected}건 선정 · 평일 하루 1회",
        "models": models, "current": current,
    }
