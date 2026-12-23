"""Quality checks an unattended run must pass before anything is delivered.

Each check answers one question a person would have noticed at the screen:
did every section load, did the model answer for every article, is any PDF
missing. A failed blocking check holds the run for review; a failed
non-blocking one is reported as a warning.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path

from app.config import settings


@dataclass
class Gate:
    name: str
    ok: bool
    detail: str = ""
    blocking: bool = True
    # A failure that may well be gone in a quarter of an hour (no network).
    passing: bool = False

    def as_dict(self) -> dict:
        return asdict(self)


def failed(gates: list[Gate], blocking: bool = True) -> list[Gate]:
    return [g for g in gates if not g.ok and g.blocking == blocking]


def crawl_gates(articles: list, report: dict) -> list[Gate]:
    n = len(articles)
    bad = report.get("failed") or []
    cut = report.get("truncated") or []
    return [
        Gate("수집 건수", n >= settings.GATE_MIN_ARTICLES,
             f"{n}건 (기준 {settings.GATE_MIN_ARTICLES}건 이상)"),
        Gate("섹션 수집", not bad and not report.get("crashed"),
             "모든 섹션 정상" if not bad else "불러오지 못한 섹션: " + ", ".join(bad)),
        Gate("수집 범위", not cut,
             "전체 범위 수집" if not cut else "페이지 상한에 닿은 섹션: " + ", ".join(cut)),
    ]


def recommend_gates(recs: list, selected_ids: list[str]) -> list[Gate]:
    n_failed = sum(1 for r in recs if r.failed)
    n = len(selected_ids)
    lo, hi = settings.GATE_MIN_SELECTED, settings.GATE_MAX_SELECTED
    if settings.AUTO_MAX_COUNT:
        # A chosen count above the usual ceiling must not hold every run; the
        # margin leaves room for watchlist articles, which are always kept.
        hi = max(hi, round(settings.AUTO_MAX_COUNT * 1.5))
    return [
        Gate("AI 추천 완료", n_failed == 0,
             "전체 기사 판단 완료" if not n_failed else f"{n_failed}건은 AI가 판단하지 못함"),
        Gate("선정 건수", lo <= n <= hi, f"{n}건 (기준 {lo}~{hi}건)"),
    ]


def fetch_gates(selected: list, fetched: list, report: dict) -> list[Gate]:
    missing = report.get("failed") or []
    short = [f.info.title[:24] for f in fetched if len(f.content.strip()) < 200]
    return [
        Gate("본문·PDF 수집", len(missing) <= settings.GATE_MAX_FETCH_FAILED,
             f"{len(fetched)}/{len(selected)}건 수집"
             + ("" if not missing else " · 빠진 기사: "
                + ", ".join(f"{m['title'][:24]}({m['reason']})" for m in missing[:5])
                + (" 외" if len(missing) > 5 else ""))),
        Gate("본문 길이", not short,
             "정상" if not short else f"본문이 매우 짧은 기사 {len(short)}건: " + ", ".join(short[:5]),
             blocking=False),
    ]


def classify_gates(classification) -> list[Gate]:
    if classification is None:
        return [Gate("AI 분류", False, "분류 결과 없음")]
    from app.services import taxonomy

    un = classification.unclassified_count
    bucket = taxonomy.path_of(taxonomy.FALLBACK_CODE)
    return [
        Gate("AI 분류", not classification.is_fallback,
             "정상" if not classification.is_fallback
             else f"분류 실패 — 전부 '{bucket}'로 들어감 ({classification.fallback_reason[:80]})"),
        Gate("미분류 기사", un <= settings.GATE_MAX_UNCLASSIFIED,
             f"{un}건 (기준 {settings.GATE_MAX_UNCLASSIFIED}건 이하)"),
    ]


def output_gates(pdf: Path, zip_path: Path, n_articles: int) -> list[Gate]:
    pages = 0
    try:
        from pypdf import PdfReader
        pages = len(PdfReader(str(pdf)).pages)
    except Exception as e:
        return [Gate("합본 PDF", False, f"열 수 없음: {type(e).__name__}")]
    return [
        Gate("합본 PDF", pages >= n_articles and pdf.stat().st_size > 10_000,
             f"{pages}쪽 / 기사 {n_articles}건"),
        Gate("ZIP", zip_path.exists() and zip_path.stat().st_size > 0, "생성됨"),
    ]


def login_gates(login: dict) -> list[Gate]:
    relay = login.get("path") == "relay"
    return [Gate("기기 인증 경로", not relay,
                 "브라우저가 보안프로그램에 직접 연결" if not relay else
                 "브라우저가 보안프로그램에 닿지 못해 대리 전달로 로그인했습니다 "
                 "(지금은 동작하지만 브라우저 권한 설정을 확인해 주세요)",
                 blocking=False)]


def budget_gates(usage_summary: dict) -> list[Gate]:
    budget, used = usage_summary.get("budget") or 0, usage_summary.get("total_tokens", 0)
    ok = not budget or used < budget * 0.8
    return [Gate("토큰 사용량", ok, f"{used:,} / 상한 {budget:,}" if budget else f"{used:,}",
                 blocking=False)]
