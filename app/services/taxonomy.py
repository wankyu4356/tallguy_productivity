"""UAMCO's table of contents — the one place the clipping taxonomy is defined.

Six categories, from the team's search-query workbook (뉴스클리핑 검색식,
"카테고리" sheet). Everything else is derived from here: the codes the model
answers with (and the JSON-schema enum that holds it to them), the empty tree
an answer is poured into, the bucket for articles nobody could place, the
outline printed into the prompt, and the path → code map used to learn from
edits made on the review page.

Only the structure lives in code. Which companies are portfolio companies,
which are up for sale and who the co-GP partners are come from the workbook
the user uploads (app/services/watchlist.py) and stay on their machine.
"""
from __future__ import annotations

from dataclasses import dataclass

from app.models.schemas import (
    ClassificationCategory, ClassificationSubcategory, ClassificationSubItem,
)

# Bump whenever the tree changes. Eval records carry it, and learning from
# past review edits only uses records made under the same tree.
VERSION = "uamco-2026-12"


@dataclass(frozen=True)
class Item:
    code: str
    name: str
    desc: str


@dataclass(frozen=True)
class Sub:
    name: str
    code: str | None = None          # None when the subcategory is split into items
    desc: str = ""
    items: tuple[Item, ...] = ()


@dataclass(frozen=True)
class Category:
    name: str
    subs: tuple[Sub, ...]


TAXONOMY: tuple[Category, ...] = (
    Category("유암코와 매각 추진 피투자회사", (
        Sub("유암코", "uamco",
            "유암코(연합자산관리)가 인수·매각·투자·출자·운용 주체로 나오거나, 실적·인사·펀드 결성 등 자사 이야기"),
        Sub("매각 추진 피투자회사", "sale_portfolio",
            "관심 목록의 매각 추진 회사가 주인공: 매각 절차, 원매자, 실적, 노사"),
        Sub("원매자 동향과 매각 대상 업황", "sale_market",
            "매각 추진 회사의 업종에서 인수를 검토하는 기업(원매자 후보)의 움직임과 그 업종의 업황(선가·수주·수요)"),
    )),
    Category("피투자회사 동향", (
        Sub("Buy-out 피투자회사", "buyout",
            "관심 목록의 Buy-out 피투자회사가 주인공 (매각 추진 회사 제외)"),
        Sub("기타 피투자회사", "portfolio_other",
            "관심 목록의 그 밖의 피투자회사가 주인공"),
        Sub("피투자회사 업종 동향", items=(
            Item("ind_aero", "항공 부품", "항공기 부품 수주와 정비(MRO) 시장"),
            Item("ind_battery", "2차전지·ESS·태양광", "배터리 소재·셀, ESS, 태양광 업황과 원자재 가격"),
            Item("ind_semi", "반도체", "반도체 설계·후공정·장비 업황"),
            Item("ind_paper", "제지·포장재", "제지·포장재 업황과 펄프 가격"),
            Item("ind_consumer", "화장품·식품", "화장품·식품 제조와 수출"),
            Item("ind_display", "디스플레이 부품", "디스플레이 패널과 부품 업황"),
            Item("ind_shipequip", "조선기자재", "조선기자재 수주와 납품"),
            Item("ind_auto", "자동차 부품·기계", "자동차 부품, 건설기계·산업기계 부품"),
            Item("ind_env", "환경·폐기물", "폐기물 처리와 환경 설비 업황, 환경 규제"),
            Item("ind_etc", "기타 업종", "피투자회사와 관련 있는 그 밖의 업종 동향"),
        )),
    )),
    Category("부실기업과 구조조정", (
        Sub("부실 징후와 유동성 위기", "distress",
            "신용등급 하향, 감사의견 거절, 계속기업 불확실성, 자본잠식, 어음 부도, 기한이익상실, 자금난"),
        Sub("회생·파산과 워크아웃", "insolvency",
            "회생절차·법정관리 신청과 개시 결정, 파산, 워크아웃·자율협약, 채권단 협의, 부실징후기업 선정"),
        Sub("구조조정 기업 M&A", "cr_deal",
            "회생·워크아웃·채권단 관리 기업의 매각과 인수, 스토킹호스, 인가 전 M&A, 회생계획 인가, P플랜, ARS"),
        Sub("부동산 PF와 건설", "pf",
            "PF 부실, 브릿지론, PF 사업장·PF 채권 매각과 공매, PF 정상화, 건설사 법정관리, 책임준공"),
        Sub("업종 구조조정", "industry_cr",
            "석유화학·철강 등 정부 주도 업종 재편, 설비 감축, 채권단 지원"),
        Sub("NPL 매각과 금융권 건전성", "npl",
            "은행·2금융권 부실채권(NPL) 매각 입찰과 낙찰, 연체율, 고정이하여신비율"),
    )),
    Category("구조조정 법령과 판례", (
        Sub("구조조정·도산 법제와 판례", "law_cr",
            "기촉법·워크아웃 제도, 채무자회생법·DIP 금융·회생법원 실무, 도산 관련 판결(회생채권·출자전환), "
            "기업활력법·사업재편 승인·구조조정 세제"),
        Sub("사모펀드·M&A·채권 회수 법제", "law_market",
            "사모펀드 규제(LBO·차입 규제, 기관전용 사모펀드), 의무공개매수·이사 충실의무 등 상장사 M&A 법제, "
            "채권추심·대부업·개인채무자보호법 등 채권 회수 법제"),
    )),
    Category("M&A와 자본시장", (
        Sub("사모펀드 인수·매각", "pe_deal", "사모펀드(PEF)가 사거나 파는 거래"),
        Sub("경영권 매각과 입찰", "sale_process",
            "매물로 나온 기업, 매각 착수, 예비·본입찰, 우선협상대상자, 대기업 계열사·사업부·비핵심 자산 매각"),
        Sub("거래 종결과 인수금융", "closing",
            "주식매매계약(SPA) 체결, 잔금 납입, 거래 종결, 인수금융 조달·리파이낸싱·리캡"),
        Sub("메자닌과 유상증자", "mezz",
            "전환사채(CB)·교환사채(EB)·상환전환우선주(RCPS)·제3자배정 유상증자, 사모펀드 참여 건 우선"),
        Sub("투자금 회수", "exit", "블록딜, 구주매출, IPO를 통한 회수, 엑시트"),
        Sub("기타 자본시장 동향", "market_etc", "위 어디에도 맞지 않는 금융·자본시장 기사"),
    )),
    Category("협업 운용사와 NPL 경쟁사", (
        Sub("Co-GP 파트너 운용사", "partners",
            "관심 목록의 공동 운용(Co-GP) 파트너 운용사와 그 펀드의 동향"),
        Sub("NPL 투자사", "npl_peers",
            "NPL 투자사(F&I 계열사, 캠코 등) 자체의 매입 실적·자금 조달·점유율·조직"),
        Sub("구조조정 펀드", "cr_funds",
            "기업구조혁신펀드, PF 정상화 펀드 등 구조조정 펀드 조성과 운용사 선정"),
    )),
)

# Where an article goes when nobody could place it (the model skipped it, or
# classification failed outright).
FALLBACK_CODE = "market_etc"


def _leaves():
    """(code, category, sub, item_or_None) for every place an article can go."""
    for cat in TAXONOMY:
        for sub in cat.subs:
            if sub.items:
                for item in sub.items:
                    yield item.code, cat, sub, item
            else:
                yield sub.code, cat, sub, None


CODES: tuple[str, ...] = tuple(code for code, *_ in _leaves())
_RANK = {code: i for i, code in enumerate(CODES)}


def rank(code: str) -> int:
    """Position of a code in reading order (unknown codes last)."""
    return _RANK.get(code, len(CODES))


def path_of(code: str) -> str:
    """"Category > Sub[ > Item]" — the same string the review page records."""
    for c, cat, sub, item in _leaves():
        if c == code:
            return f"{cat.name} > {sub.name}" + (f" > {item.name}" if item else "")
    raise KeyError(code)


def placement_to_code() -> dict[str, str]:
    """Review-page path → code. A subcategory that is split into items can
    still receive an article directly on the review page; that counts as its
    last item (the "기타" one)."""
    out = {path_of(code): code for code in CODES}
    for cat in TAXONOMY:
        for sub in cat.subs:
            if sub.items:
                out[f"{cat.name} > {sub.name}"] = sub.items[-1].code
    return out


def empty_tree() -> list[ClassificationCategory]:
    """A fresh tree with every heading and no articles."""
    return [
        ClassificationCategory(name=cat.name, subcategories=[
            ClassificationSubcategory(
                name=sub.name,
                sub_items=[ClassificationSubItem(name=i.name) for i in sub.items])
            for sub in cat.subs])
        for cat in TAXONOMY
    ]


def slots(tree: list[ClassificationCategory]) -> dict[str, list[str]]:
    """code → the article list it fills, in a tree made by empty_tree()."""
    out: dict[str, list[str]] = {}
    for cat_def, cat in zip(TAXONOMY, tree):
        for sub_def, sub in zip(cat_def.subs, cat.subcategories):
            if sub_def.items:
                for item_def, item in zip(sub_def.items, sub.sub_items):
                    out[item_def.code] = item.articles
            else:
                out[sub_def.code] = sub.articles
    return out


def outline() -> str:
    """The taxonomy as the model reads it: headings, [code] and what goes there."""
    lines = []
    for n, cat in enumerate(TAXONOMY, 1):
        lines.append(f"{n}. {cat.name}")
        for letter, sub in zip("ABCDEFGHIJ", cat.subs):
            if sub.items:
                lines.append(f"   {letter}. {sub.name}")
                lines.extend(f"      - {i.name} [{i.code}]: {i.desc}" for i in sub.items)
            else:
                lines.append(f"   {letter}. {sub.name} [{sub.code}]: {sub.desc}")
    return "\n".join(lines)


def headings() -> str:
    """The bare table of contents, no codes — for people (docs, README)."""
    lines = []
    for n, cat in enumerate(TAXONOMY, 1):
        lines.append(f"{n}. {cat.name}")
        for letter, sub in zip("ABCDEFGHIJ", cat.subs):
            lines.append(f"   {letter}. {sub.name}")
            lines.extend(f"      - {i.name}" for i in sub.items)
    return "\n".join(lines)
