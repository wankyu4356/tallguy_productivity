"""UAMCO's table of contents — the one place the clipping taxonomy is defined.

Six categories, from the team's search-query workbook (뉴스클리핑 검색식,
"카테고리" sheet). The industry headings under "피투자회사 업종 동향" come
from a fixed catalog (INDUSTRIES); which of them appear is chosen with
checkboxes on the settings page and saved as TOC_INDUSTRIES in .env (empty =
the ones marked default below).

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
    ClassificationCategory, ClassificationSubcategory, ClassificationSubItem,
)

# Bump when the fixed headings change. Eval records carry it, and learning
# from past review edits only uses records made under the same version; within
# it, each edit is still checked path by path against the current table, so a
# different industry selection drops only the edits it no longer has room for.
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
_ETC = Item(ETC_CODE, "기타 업종", "피투자회사와 관련 있는 그 밖의 업종 동향")
_INDUSTRY_SUB = "피투자회사 업종 동향"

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

_HEAD = Category("유암코와 매각 추진 피투자회사", (
    Sub("유암코", "uamco",
        "유암코(연합자산관리)가 인수·매각·투자·출자·운용 주체로 나오거나, 실적·인사·펀드 결성 등 자사 이야기"),
    Sub("매각 추진 피투자회사", "sale_portfolio",
        "관심 목록의 매각 추진 회사가 주인공: 매각 절차, 원매자, 실적, 노사"),
    Sub("원매자 동향과 매각 대상 업황", "sale_market",
        "매각 추진 회사의 업종에서 인수를 검토하는 기업(원매자 후보)의 움직임과 그 업종의 업황(선가·수주·수요)"),
))
_PORTFOLIO = "피투자회사 동향"
_PORTFOLIO_SUBS = (
    Sub("Buy-out 피투자회사", "buyout",
        "관심 목록의 Buy-out 피투자회사가 주인공 (매각 추진 회사 제외)"),
    Sub("기타 피투자회사", "portfolio_other",
        "관심 목록의 그 밖의 피투자회사가 주인공"),
)
_TAIL = (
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


def _industry_sub(industries: tuple[Industry, ...]) -> Sub:
    if not industries:
        return Sub(_INDUSTRY_SUB, ETC_CODE, "피투자회사와 관련 있는 업종 동향")
    return Sub(_INDUSTRY_SUB, items=tuple(Item(i.code, i.name, i.desc) for i in industries) + (_ETC,))


class Toc:
    """One table of contents: the fixed headings plus a set of industries."""

    def __init__(self, industries: tuple[Industry, ...]):
        self.industries = tuple(industries)
        self.categories: tuple[Category, ...] = (
            _HEAD,
            Category(_PORTFOLIO, _PORTFOLIO_SUBS + (_industry_sub(self.industries),)),
            *_TAIL,
        )
        # (code, category, sub, item_or_None) for every place an article can go.
        self._leaves = tuple(
            (item.code, cat, sub, item) if item else (sub.code, cat, sub, None)
            for cat in self.categories for sub in cat.subs
            for item in (sub.items or (None,)))
        self.codes: tuple[str, ...] = tuple(code for code, *_ in self._leaves)
        self._rank = {code: i for i, code in enumerate(self.codes)}
        self._paths = {code: f"{cat.name} > {sub.name}" + (f" > {item.name}" if item else "")
                       for code, cat, sub, item in self._leaves}

    def rank(self, code: str) -> int:
        """Position of a code in reading order (unknown codes last)."""
        return self._rank.get(code, len(self.codes))

    def path_of(self, code: str) -> str:
        """"Category > Sub[ > Item]" — the same string the review page records."""
        return self._paths[code]

    def placement_to_code(self) -> dict[str, str]:
        """Review-page path → code. A subcategory that is split into items can
        still receive an article directly on the review page; that counts as
        its last item (the "기타" one)."""
        out = {path: code for code, path in self._paths.items()}
        for cat in self.categories:
            for sub in cat.subs:
                if sub.items:
                    out[f"{cat.name} > {sub.name}"] = sub.items[-1].code
        return out

    def empty_tree(self) -> list[ClassificationCategory]:
        """A fresh tree with every heading and no articles."""
        return [
            ClassificationCategory(name=cat.name, subcategories=[
                ClassificationSubcategory(
                    name=sub.name,
                    sub_items=[ClassificationSubItem(name=i.name) for i in sub.items])
                for sub in cat.subs])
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
            subs = {s.name: s for s in cat.subcategories}
            for sub_def in cat_def.subs:
                sub = subs.get(sub_def.name)
                if sub is None:
                    continue
                if not sub_def.items:
                    out[sub_def.code] = sub.articles
                    continue
                items = {i.name: i for i in sub.sub_items}
                for item_def in sub_def.items:
                    if item_def.name in items:
                        out[item_def.code] = items[item_def.name].articles
        return out

    def order(self, slot: dict[str, list[str]]) -> list[str]:
        """Article ids in reading order, from a slots() map."""
        return [aid for code in self.codes for aid in slot.get(code, [])]

    def outline(self) -> str:
        """The taxonomy as the model reads it: headings, [code] and what goes there."""
        lines = []
        for n, cat in enumerate(self.categories, 1):
            lines.append(f"{n}. {cat.name}")
            for letter, sub in zip("ABCDEFGHIJ", cat.subs):
                if sub.items:
                    lines.append(f"   {letter}. {sub.name}")
                    lines.extend(f"      - {i.name} [{i.code}]: {i.desc}" for i in sub.items)
                else:
                    lines.append(f"   {letter}. {sub.name} [{sub.code}]: {sub.desc}")
        return "\n".join(lines)

    def headings(self) -> str:
        """The bare table of contents, no codes — for people (docs, README)."""
        lines = []
        for n, cat in enumerate(self.categories, 1):
            lines.append(f"{n}. {cat.name}")
            for letter, sub in zip("ABCDEFGHIJ", cat.subs):
                lines.append(f"   {letter}. {sub.name}")
                lines.extend(f"      - {i.name}" for i in sub.items)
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
