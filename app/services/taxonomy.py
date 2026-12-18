"""UAMCO's table of contents — the one place the clipping taxonomy is defined.

Seven headings, in the order the report prints them:

  1. 인수/투자유치   2. 투자회수   3. 기타 IB 동향   4. 채권
  5. PF/건설부동산   6. 은행       7. 포트폴리오 산업별 동향

The first six are fixed and hold their articles directly. The seventh is
split by the industries of UAMCO's portfolio, chosen from a fixed catalog
(INDUSTRIES) with checkboxes on the settings page and saved as TOC_INDUSTRIES
in .env (empty = the ones marked default below), with 기타 업종 last.

Everything else is derived from the current table, `current()`: the codes the
model answers with (and the JSON-schema enum that holds it to them), the empty
tree an answer is poured into, the bucket for articles nobody could place, the
outline printed into the prompt, and the path → code map used to learn from
edits made on the review page. A run takes one `current()` and uses it
throughout, so changing the selection mid-run cannot mix two tables.

Only the structure and generic industry names live in code. Which companies
are portfolio companies, which are up for sale and who the co-GP partners are
come from the workbook the user uploads (app/services/watchlist.py) and stay
on their machine.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

from app.models.schemas import (
    ClassificationCategory, ClassificationSubcategory,
)

# Bump when the fixed headings change. Eval records carry it, and learning
# from past review edits only uses records made under the same version; within
# it, each edit is still checked path by path against the current table, so a
# different industry selection drops only the edits it no longer has room for.
VERSION = "uamco-ib-2026-12"

LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"


@dataclass(frozen=True)
class Sub:
    code: str
    name: str
    desc: str = ""


@dataclass(frozen=True)
class Category:
    """A heading of the report. With a code it holds articles itself;
    otherwise they go in its subheadings."""
    name: str
    code: str | None = None
    desc: str = ""
    subs: tuple[Sub, ...] = ()


@dataclass(frozen=True)
class Industry:
    code: str
    name: str
    desc: str
    group: str
    default: bool = False
    # How the team's workbook may name it in an "업종 ..." topic (lower case,
    # no spaces).
    words: tuple[str, ...] = ()


# --- the industry catalog ----------------------------------------------------
# Defaults: the industries the team's workbook already clips as "업종" topics,
# plus those that three or more portfolio companies work in. The rest are
# there to be switched on. Catalog order is the order they appear in.

INDUSTRY_GROUPS = ("소재·부품", "기계·조선·항공", "에너지·환경·건설", "소비재·서비스", "바이오·IT·미디어")

INDUSTRIES: tuple[Industry, ...] = (
    Industry("ind_semi", "반도체", "반도체 설계·제조·후공정과 장비·소재 업황",
             "소재·부품", True, ("반도체", "파운드리", "웨이퍼")),
    Industry("ind_display", "디스플레이 부품", "디스플레이 패널과 부품·소재 업황",
             "소재·부품", True, ("디스플레이", "oled", "lcd")),
    Industry("ind_battery", "2차전지·ESS", "배터리 소재·셀, ESS 수주, 리튬 등 원자재 가격",
             "소재·부품", True, ("2차전지", "이차전지", "배터리", "ess", "양극재", "음극재")),
    Industry("ind_paper", "제지·포장재", "제지·포장재 업황과 펄프 가격",
             "소재·부품", True, ("제지", "포장재", "포장", "골판지", "펄프")),
    Industry("ind_electronics", "전자부품", "전자부품·PCB와 가전·IT 기기 수요",
             "소재·부품", False, ("전자부품", "pcb", "mlcc", "가전")),
    Industry("ind_steel", "철강·비철금속", "철강·구리·알루미늄 등 금속 소재 시황과 가격",
             "소재·부품", False, ("철강", "비철", "금속소재")),
    Industry("ind_chem", "석유화학·정유", "석유화학·정유 업황, 유가와 제품 스프레드",
             "소재·부품", False, ("석유화학", "화학", "정유")),
    Industry("ind_auto", "자동차 부품", "완성차 생산·판매와 자동차 부품 업황",
             "기계·조선·항공", True, ("자동차", "완성차", "전기차")),
    Industry("ind_machinery", "기계·금속 가공", "건설기계·산업기계와 부품, 주조·금속 가공 업황",
             "기계·조선·항공", True, ("기계", "공작기계", "건설기계", "금속가공", "주조")),
    Industry("ind_shipequip", "조선기자재", "조선기자재 수주와 납품, 선박 발주 흐름",
             "기계·조선·항공", True, ("조선기자재",)),
    Industry("ind_aero", "항공 부품", "항공기 부품 수주와 정비(MRO), 항공·방산 수요",
             "기계·조선·항공", True, ("항공", "방산", "mro")),
    Industry("ind_shipbuilding", "조선·해운", "조선사 수주·선가와 해운 운임",
             "기계·조선·항공", False, ("조선", "해운", "선박")),
    Industry("ind_solar", "태양광·신재생", "태양광 셀·모듈 업황, 신재생에너지 정책과 발전 사업",
             "에너지·환경·건설", True, ("태양광", "신재생", "풍력")),
    Industry("ind_env", "환경·폐기물", "폐기물 처리·재활용과 환경 설비 업황, 환경 규제",
             "에너지·환경·건설", True, ("환경", "폐기물", "재활용")),
    Industry("ind_construction", "건설·건자재", "건설 경기와 착공, 건자재 수요와 가격",
             "에너지·환경·건설", True, ("건설", "건자재", "시멘트")),
    Industry("ind_cosmetics", "화장품", "화장품 제조(ODM·OEM)와 수출",
             "소비재·서비스", True, ("화장품", "뷰티")),
    Industry("ind_food", "식품", "가공식품 제조와 원재료 가격, 식품 수출",
             "소비재·서비스", False, ("식품", "음료")),
    Industry("ind_retail", "유통·생활 서비스", "유통·외식·생활 서비스 업황과 소비 동향",
             "소비재·서비스", False, ("유통", "외식", "소비재", "생활서비스")),
    Industry("ind_logistics", "물류·운송", "물류·택배·육상 운송 업황",
             "소비재·서비스", False, ("물류", "운송", "택배")),
    Industry("ind_bio", "바이오·제약", "제약·바이오·의료기기 기업의 실적·임상·기술이전",
             "바이오·IT·미디어", False, ("바이오", "제약", "헬스케어", "의료기기")),
    Industry("ind_software", "소프트웨어·IT 서비스", "소프트웨어·IT 서비스, 클라우드·보안",
             "바이오·IT·미디어", False, ("소프트웨어", "it서비스", "클라우드")),
    Industry("ind_media", "미디어·콘텐츠", "방송·게임·엔터테인먼트",
             "바이오·IT·미디어", False, ("미디어", "콘텐츠", "엔터", "게임")),
)
DEFAULT_INDUSTRIES: tuple[Industry, ...] = tuple(i for i in INDUSTRIES if i.default)

# Always last under the industry heading: what is related but has no heading
# of its own. With no industry selected it is the heading itself.
ETC_CODE = "ind_etc"
INDUSTRY_HEADING = "포트폴리오 산업별 동향"
_ETC = Sub(ETC_CODE, "기타 업종",
           "위 업종에 없는 산업의 업황과 기업 소식 (관심 목록 회사의 업종이거나 유암코 업무와 관련 있는 것)")

# Codes earlier versions used, for watchlists saved by them.
LEGACY_CODES = {"ind_consumer": "ind_cosmetics"}


def parse_selection(raw: str | None) -> tuple[Industry, ...]:
    """TOC_INDUSTRIES → the chosen industries, in catalog order.

    "" means the defaults and "none" means no industry headings (only the
    기타 업종 bucket). Codes this version doesn't know are ignored; if none
    are left, the defaults apply.
    """
    raw = (raw or "").strip()
    if not raw:
        return DEFAULT_INDUSTRIES
    if raw.lower() == "none":
        return ()
    wanted = {c.strip() for c in raw.split(",")}
    return tuple(i for i in INDUSTRIES if i.code in wanted) or DEFAULT_INDUSTRIES


def selection_value(codes) -> str:
    """The TOC_INDUSTRIES value for a set of codes ("" when it is the defaults)."""
    wanted = set(codes)
    chosen = [i.code for i in INDUSTRIES if i.code in wanted]
    if set(chosen) == {i.code for i in DEFAULT_INDUSTRIES}:
        return ""
    return ",".join(chosen) or "none"


def industry_for_topic(title: str) -> str:
    """The industry an "업종 ..." topic title names (longest matching word
    wins, so 조선기자재 beats 조선), or the 기타 업종 bucket."""
    t = title.replace(" ", "").lower()
    best, best_len = ETC_CODE, 0
    for ind in INDUSTRIES:
        for word in ind.words:
            if word in t and len(word) > best_len:
                best, best_len = ind.code, len(word)
    return best


# --- the fixed headings --------------------------------------------------------

FIXED: tuple[Category, ...] = (
    Category("인수/투자유치", "deal",
             "기업·사업부·지분의 인수와 경영권 거래(매각 착수, 예비·본입찰, 우선협상대상자, 주식매매계약, "
             "거래 종결, 인수금융), 회생·워크아웃 기업의 M&A, 기업의 투자 유치(프리IPO·시리즈 투자, "
             "제3자배정 유상증자, CB·EB·RCPS 등 메자닌)"),
    Category("투자회수", "exit",
             "사모펀드·VC·유암코 등 재무적 투자자가 투자한 회사나 지분을 팔아 회수하는 거래: "
             "포트폴리오 매각(엑시트)과 그 입찰, 블록딜, IPO 구주매출, 리캡·배당을 통한 회수, 펀드 만기와 청산"),
    Category("기타 IB 동향", "ib_etc",
             "IPO·상장 추진과 유상증자, 펀드 결성과 출자(연기금·공제회·정책 펀드, 기업구조혁신펀드), "
             "증권사·운용사의 IB 사업과 실적, 부실 징후와 회생·워크아웃 등 기업 구조조정 절차, "
             "자본시장·구조조정 법령과 제도, 그 밖에 다른 목차에 맞지 않는 IB·자본시장 기사"),
    Category("채권", "bond",
             "회사채·여전채·CP·전단채·신종자본증권 발행과 수요예측, 금리와 스프레드, "
             "신용등급 변화, 크레딧 시장과 채권 투자, 차환"),
    Category("PF/건설부동산", "pf_re",
             "부동산 PF(브릿지론, 본PF, PF 부실과 사업장 매각, PF 정상화 펀드), 건설사의 수주·실적·유동성·"
             "신용등급·워크아웃·법정관리, 책임준공, 부동산 개발과 매매, 리츠와 부동산 펀드"),
    Category("은행", "bank",
             "은행·금융지주의 실적·자본·건전성(연체율, 고정이하여신), 부실채권(NPL) 매각 입찰과 "
             "NPL 투자사(○○F&I, 캠코 등), 은행의 기업 대출과 출자, 저축은행·캐피탈 등 2금융권 건전성"),
)

# Where an article goes when nobody could place it (the model skipped it, or
# classification failed outright).
FALLBACK_CODE = "ib_etc"


def _industry_category(industries: tuple[Industry, ...]) -> Category:
    if not industries:
        return Category(INDUSTRY_HEADING, ETC_CODE, "포트폴리오 회사와 그 업종의 업황·기업 소식")
    return Category(INDUSTRY_HEADING,
                    subs=tuple(Sub(i.code, i.name, i.desc) for i in industries) + (_ETC,))


class Toc:
    """One table of contents: the fixed headings plus a set of industries."""

    def __init__(self, industries: tuple[Industry, ...]):
        self.industries = tuple(industries)
        self.categories: tuple[Category, ...] = (*FIXED, _industry_category(self.industries))
        # (code, category, sub_or_None) for every place an article can go.
        self._leaves = tuple(
            (cat.code, cat, None) if cat.code else (sub.code, cat, sub)
            for cat in self.categories for sub in (cat.subs or (None,)))
        self.codes: tuple[str, ...] = tuple(code for code, *_ in self._leaves)
        self._rank = {code: i for i, code in enumerate(self.codes)}
        self._paths = {code: cat.name + (f" > {sub.name}" if sub else "")
                       for code, cat, sub in self._leaves}

    def rank(self, code: str) -> int:
        """Position of a code in reading order (unknown codes last)."""
        return self._rank.get(code, len(self.codes))

    def path_of(self, code: str) -> str:
        """"Category[ > Sub]" — the same string the review page records."""
        return self._paths[code]

    def placement_to_code(self) -> dict[str, str]:
        """Review-page path → code. A heading that is split into subheadings
        can still receive an article directly on the review page; that counts
        as its last subheading (the "기타" one)."""
        out = {path: code for code, path in self._paths.items()}
        for cat in self.categories:
            if cat.subs:
                out[cat.name] = cat.subs[-1].code
        return out

    def empty_tree(self) -> list[ClassificationCategory]:
        """A fresh tree with every heading and no articles."""
        return [
            ClassificationCategory(name=cat.name, subcategories=[
                ClassificationSubcategory(name=sub.name) for sub in cat.subs])
            for cat in self.categories
        ]

    def slots(self, tree: list[ClassificationCategory]) -> dict[str, list[str]]:
        """code → the article list it fills in `tree`.

        Matched by heading name, so a tree made under another selection still
        maps the headings the two share (the fixed ones always).
        """
        out: dict[str, list[str]] = {}
        cats = {c.name: c for c in tree}
        for cat_def in self.categories:
            cat = cats.get(cat_def.name)
            if cat is None:
                continue
            if cat_def.code:
                out[cat_def.code] = cat.articles
                continue
            subs = {s.name: s for s in cat.subcategories}
            for sub_def in cat_def.subs:
                if sub_def.name in subs:
                    out[sub_def.code] = subs[sub_def.name].articles
        return out

    def order(self, slot: dict[str, list[str]]) -> list[str]:
        """Article ids in reading order, from a slots() map."""
        return [aid for code in self.codes for aid in slot.get(code, [])]

    def outline(self) -> str:
        """The taxonomy as the model reads it: headings, [code] and what goes there."""
        lines = []
        for n, cat in enumerate(self.categories, 1):
            if cat.code:
                lines.append(f"{n}. {cat.name} [{cat.code}]: {cat.desc}")
                continue
            lines.append(f"{n}. {cat.name}")
            lines.extend(f"   {letter}. {sub.name} [{sub.code}]: {sub.desc}"
                         for letter, sub in zip(LETTERS, cat.subs))
        return "\n".join(lines)

    def headings(self) -> str:
        """The bare table of contents, no codes — for people (docs, README)."""
        lines = []
        for n, cat in enumerate(self.categories, 1):
            lines.append(f"{n}. {cat.name}")
            lines.extend(f"   {letter}. {sub.name}" for letter, sub in zip(LETTERS, cat.subs))
        return "\n".join(lines)


@lru_cache(maxsize=16)
def build(industries: tuple[Industry, ...]) -> Toc:
    return Toc(industries)


def current() -> Toc:
    """The table of contents as the settings page has it now."""
    from app.config import settings
    return build(parse_selection(settings.TOC_INDUSTRIES))


def default() -> Toc:
    return build(DEFAULT_INDUSTRIES)


# Shorthands on the current table, for callers that need one answer.

def codes() -> tuple[str, ...]:
    return current().codes


def rank(code: str) -> int:
    return current().rank(code)


def path_of(code: str) -> str:
    return current().path_of(code)


def placement_to_code() -> dict[str, str]:
    return current().placement_to_code()


def empty_tree() -> list[ClassificationCategory]:
    return current().empty_tree()


def slots(tree: list[ClassificationCategory]) -> dict[str, list[str]]:
    return current().slots(tree)


def outline() -> str:
    return current().outline()


def headings() -> str:
    return current().headings()


def catalog(selected: tuple[Industry, ...] | None = None) -> list[dict]:
    """The industry catalog for the settings page, grouped, with what is chosen."""
    chosen = {i.code for i in (current().industries if selected is None else selected)}
    return [{"group": g, "items": [
                {"code": i.code, "name": i.name, "desc": i.desc,
                 "default": i.default, "selected": i.code in chosen}
                for i in INDUSTRIES if i.group == g]}
            for g in INDUSTRY_GROUPS]
