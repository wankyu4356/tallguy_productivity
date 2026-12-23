"""The thebell list sections a clipping run can read, and which ones it does.

Kept out of crawler.py so pages can show them without importing Selenium.
The catalog is thebell's own menu (front/NewsList.asp?Code=xxxx): Deal,
Finance, Invest and Industry, each with its areas. Which areas a run reads is
chosen with checkboxes on the settings page and saved as CRAWL_SECTIONS in
.env; empty means the defaults, every area except Industry - 문화콘텐츠.

A group whose areas are all chosen is read as one list (its 전체 page, the
same articles in fewer page loads); otherwise each chosen area is read on its
own and labelled "Group - Area".
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Area:
    code: str
    name: str
    default: bool = True


@dataclass(frozen=True)
class Group:
    name: str                # thebell's menu name; also the label prefix
    code: str                # the group's 전체 list
    desc: str
    areas: tuple[Area, ...]


CATALOG: tuple[Group, ...] = (
    Group("Deal", "0100", "자본시장 거래: 채권·주식 발행, M&A, PF", (
        Area("0101", "채권"), Area("0102", "주식"), Area("0103", "M&A"),
        Area("0104", "프로젝트 파이낸스"), Area("0105", "기타"))),
    Group("Finance", "0200", "금융회사: 은행, 증권, 보험, 2금융권, 크레딧", (
        Area("0201", "은행"), Area("0202", "증권"), Area("0203", "보험"),
        Area("0204", "2금융"), Area("0205", "크레딧"))),
    Group("Invest", "0300", "투자업계: IB, 자산운용, PEF·VC, 연기금", (
        Area("0301", "IB"), Area("0302", "자산운용"), Area("0303", "PEF/벤처캐피탈"),
        Area("0304", "연기금"))),
    Group("Industry", "0400", "산업별 기업 소식", (
        Area("0401", "테크"), Area("0402", "제조"), Area("0403", "에너지"),
        Area("0404", "운송"), Area("0405", "리테일"), Area("0406", "헬스바이오"),
        Area("0407", "건설부동산"), Area("0408", "중소기업"),
        Area("0409", "문화콘텐츠", default=False))),
)
AREA_CODES: tuple[str, ...] = tuple(a.code for g in CATALOG for a in g.areas)
DEFAULT_CODES: frozenset[str] = frozenset(a.code for g in CATALOG for a in g.areas if a.default)


def parse_selection(raw: str | None) -> frozenset[str]:
    """CRAWL_SECTIONS → the chosen area codes ("" or nothing known = defaults)."""
    raw = (raw or "").strip()
    if not raw:
        return DEFAULT_CODES
    chosen = frozenset(c.strip() for c in raw.split(",")) & frozenset(AREA_CODES)
    return chosen or DEFAULT_CODES


def selection_value(codes) -> str:
    """The CRAWL_SECTIONS value for a set of area codes ("" for the defaults)."""
    wanted = set(codes)
    chosen = [c for c in AREA_CODES if c in wanted]
    return "" if set(chosen) == DEFAULT_CODES else ",".join(chosen)


def selected_codes() -> frozenset[str]:
    from app.config import settings
    return parse_selection(settings.CRAWL_SECTIONS)


def plan(codes=None) -> list[tuple[str, str]]:
    """(label, code) for each list a run reads, in menu order."""
    chosen = selected_codes() if codes is None else set(codes)
    out: list[tuple[str, str]] = []
    for g in CATALOG:
        picked = [a for a in g.areas if a.code in chosen]
        if len(picked) == len(g.areas):
            out.append((g.name, g.code))
        else:
            out.extend((f"{g.name} - {a.name}", a.code) for a in picked)
    return out


def overview(codes=None) -> list[dict]:
    """Per group: how a run reads it, for the home page and the settings page.

    {"name", "code", "desc", "lists": lists read (0 = left out), "whole": bool,
     "areas": [{"code", "name", "default", "selected"}], "excluded": [names]}
    """
    chosen = selected_codes() if codes is None else set(codes)
    out = []
    for g in CATALOG:
        picked = [a for a in g.areas if a.code in chosen]
        whole = len(picked) == len(g.areas)
        out.append({
            "name": g.name, "code": g.code, "desc": g.desc,
            "lists": 1 if whole else len(picked), "whole": whole,
            "areas": [{"code": a.code, "name": a.name, "default": a.default,
                       "selected": a.code in chosen} for a in g.areas],
            "excluded": [a.name for a in g.areas if a.code not in chosen],
        })
    return out
