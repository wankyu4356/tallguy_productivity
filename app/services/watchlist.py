"""UAMCO's watchlist: portfolio companies, sale targets, partners, search terms.

Read from the team's search-query workbook (뉴스클리핑 검색식_*.xlsx) that the
user uploads on the settings page. The workbook is internal and the repository
is public, so none of it is ever written into code: the parsed summary is kept
on the user's machine (state/watchlist.json, next to .env) and goes nowhere but
the prompts sent to Claude.

Workbook shape this reads (header names, not cell positions, so columns can move):
  "피투자회사" sheet — 회사 | 구분 | 사업 내용 | 사업 키워드 | ... | Comment
      구분: B = Buy-out, B- = Buy-out needing co-GP consent, TFT = sale in progress
  "검색식" sheet     — No | 세부 주제 | 네이버 검색식 | ...
      No like "2-13"; the first digit is the clipping category (1~6).
"""
from __future__ import annotations

import io
import json
import re
from datetime import datetime
from difflib import SequenceMatcher
from pathlib import Path

from app.config import settings
from app.utils.logging import get_logger

logger = get_logger(__name__)

FORMAT = 1
MAX_BYTES = 5 * 1024 * 1024
MAX_ROWS = 3000

# Search-sheet topic number → taxonomy code (app/services/taxonomy.py). Topics
# of category 2 are read from their title instead (company groups vs "업종 ..."),
# and an unknown number falls back to its category's default.
_TOPIC_CODES = {
    "1-01": "uamco", "1-02": "sale_portfolio",
    "1-03": "sale_market", "1-04": "sale_market", "1-05": "sale_market",
    "3-01": "distress", "3-02": "distress", "3-03": "insolvency", "3-04": "cr_deal",
    "3-05": "cr_deal", "3-06": "cr_deal", "3-07": "insolvency", "3-08": "pf", "3-09": "pf",
    "3-10": "industry_cr", "3-11": "npl", "3-12": "npl",
    "4-01": "law_cr", "4-02": "law_cr", "4-03": "law_cr", "4-04": "law_market",
    "4-05": "law_market", "4-06": "law_market", "4-07": "law_cr",
    "5-01": "pe_deal", "5-02": "sale_process", "5-03": "sale_process", "5-04": "closing",
    "5-05": "mezz", "5-06": "exit", "5-07": "sale_process", "5-08": "closing",
    "6-01": "partners", "6-02": "partners", "6-03": "partners",
    "6-04": "npl_peers", "6-05": "cr_funds",
}
_CATEGORY_DEFAULT = {"1": "sale_market", "2": "portfolio_other", "3": "distress",
                     "4": "law_cr", "5": "market_etc", "6": "partners"}
# Topics whose search terms are company names (they go into the company lists).
_NAME_CODES = {"uamco", "sale_portfolio", "buyout", "portfolio_other", "partners", "npl_peers"}
# Topics whose search terms are shown to the model as hints for that heading.
_HINT_CODES = {"sale_market", "cr_funds"}

GROUP_LABELS = {"sale": "매각 추진", "buyout": "Buy-out", "other": "기타"}
# Rows starting with this are samples in the downloadable template, never data.
EXAMPLE = "(예시)"
_GROUP_CODES = {"sale": "sale_portfolio", "buyout": "buyout", "other": "portfolio_other"}


# --- reading the workbook ------------------------------------------------------

def _text(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return re.sub(r"\s+", " ", str(v)).strip()


def _norm(s: str) -> str:
    return re.sub(r"[\s\"'().,·\-_/&]", "", s).lower()


def _header(rows: list[list[str]], *required: str) -> tuple[int, dict[str, int]] | None:
    """(row index, {wanted name: column}) of the first row holding every name.
    A header matches exactly (spaces ignored) or, failing that, by containment."""
    for r, cells in enumerate(rows[:40]):
        keys = [_norm(c) for c in cells]
        found: dict[str, int] = {}
        for name in required:
            want = _norm(name)
            col = next((i for i, k in enumerate(keys) if k == want), None)
            if col is None:
                col = next((i for i, k in enumerate(keys) if k and want in k), None)
            if col is not None:
                found[name] = col
        if len(found) == len(required):
            return r, found
    return None


def _optional(rows, r: int, *names: str) -> dict[str, int]:
    keys = [_norm(c) for c in rows[r]]
    out = {}
    for name in names:
        want = _norm(name)
        col = next((i for i, k in enumerate(keys) if k == want), None)
        if col is None:
            col = next((i for i, k in enumerate(keys) if k and want in k), None)
        if col is not None:
            out[name] = col
    return out


def _changed_on(rows) -> str:
    for cells in rows[:12]:
        for c in cells:
            m = re.search(r"last\s*changed\s*on\s*:?\s*(.+)", c, re.I)
            if m:
                return m.group(1).strip()[:40]
    return ""


def _split_top(cell: str) -> list[str]:
    """Split on commas that are not inside parentheses."""
    parts, depth, cur = [], 0, []
    for ch in cell:
        if ch in "(（":
            depth += 1
        elif ch in ")）":
            depth = max(0, depth - 1)
        if ch in ",，" and depth == 0:
            parts.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
    parts.append("".join(cur))
    return [p.strip() for p in parts if p.strip()]


def _name_aliases(part: str) -> tuple[str, list[str]]:
    """'한빛정밀 (HB정밀)' → ('한빛정밀', ['HB정밀'])."""
    m = re.match(r"^(.*?)\s*[(（]([^()（）]*)[)）]\s*$", part)
    if not m:
        return part.strip(), []
    return m.group(1).strip(), [a.strip() for a in re.split(r"[,，/]", m.group(2)) if a.strip()]


def _group(tag: str) -> str:
    toks = {t.strip().upper() for t in re.split(r"[,，/]", tag) if t.strip()}
    if "TFT" in toks or "매각" in tag:
        return "sale"
    if any(t.startswith("B") for t in toks):         # "B", "B-"
        return "buyout"
    return "other"


def _keywords(cell: str, limit: int = 5) -> list[str]:
    out = []
    for kw in _split_top(cell):
        kw = re.sub(r"\s*[(（][^()（）]*[)）]", "", kw).strip()
        if kw and kw not in ("-", "–") and kw not in out:
            out.append(kw)
    return out[:limit]


_QUERY_TOKEN = re.compile(r'(\|)|([+-]?)("[^"]*"|[^\s"|]+)')


def _query_terms(query: str) -> tuple[list[str], list[str], list[str]]:
    """Naver syntax → (terms, required, excluded).

    '|' separates alternatives. Inside one alternative a space means "and", so
    its words stay together as one term. +word must appear and -word must not,
    wherever they are written: 'A | "B C" D +E -F' → (['A', 'B C D'], ['E'], ['F']).
    """
    terms, must, exclude, words = [], [], [], []
    for bar, sign, token in _QUERY_TOKEN.findall(query.replace("“", '"').replace("”", '"')):
        if bar:
            if words:
                terms.append(" ".join(words))
            words = []
            continue
        word = token.strip('"').strip()
        if not re.search(r"\w", word):
            continue
        (must if sign == "+" else exclude if sign == "-" else words).append(word)
    if words:
        terms.append(" ".join(words))
    return terms, must, exclude


def _topic_code(no: str, title: str) -> str:
    cat = no.split("-")[0]
    t = title.replace(" ", "")
    if cat == "2":
        if t.startswith("업종"):
            from app.services import taxonomy
            return taxonomy.industry_for_topic(t[2:])
        return "buyout" if "buy-out" in t.lower() or "바이아웃" in t else "portfolio_other"
    if no in _TOPIC_CODES:
        return _TOPIC_CODES[no]
    if cat == "6":
        if "npl" in t.lower():
            return "npl_peers"
        if "펀드" in t and "파트너" not in t:
            return "cr_funds"
    return _CATEGORY_DEFAULT.get(cat, "market_etc")


def _similar(a: str, b: str) -> bool:
    a2, b2 = _norm(a), _norm(b)
    if not a2 or not b2:
        return False
    if a2 == b2:
        return True
    short, long_ = sorted((a2, b2), key=len)
    if len(short) >= 3 and long_.startswith(short):
        return True
    return SequenceMatcher(None, a2, b2).ratio() >= 0.75


def _sheet_rows(ws) -> list[list[str]]:
    rows = []
    for i, row in enumerate(ws.iter_rows(values_only=True)):
        if i >= MAX_ROWS:
            break
        rows.append([_text(v) for v in row])
    return rows


def parse_workbook(data: bytes) -> dict:
    """The watchlist held in a workbook. Raises ValueError with a message for
    the person when the file is not the expected kind."""
    if len(data) > MAX_BYTES:
        raise ValueError("파일이 너무 커요 (5MB 이하 엑셀만 올릴 수 있어요).")
    if not data.startswith(b"PK"):
        raise ValueError("엑셀(.xlsx) 파일이 아니에요.")
    try:
        from openpyxl import load_workbook
        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except ImportError:
        raise ValueError("엑셀을 읽는 구성 요소(openpyxl)가 없어요. 빌드.bat으로 다시 설치해 주세요.")
    except Exception as e:
        raise ValueError(f"엑셀 파일을 열 수 없어요 ({type(e).__name__}).")

    company_rows = topic_rows = None
    company_hdr = topic_hdr = None
    try:
        sheets = sorted(wb.worksheets, key=lambda ws: ("피투자" not in ws.title, "검색식" not in ws.title))
        for ws in sheets:
            rows = _sheet_rows(ws)
            if company_rows is None and (h := _header(rows, "회사", "구분")):
                company_rows, company_hdr = rows, h
            elif topic_rows is None and (h := _header(rows, "No", "검색식")):
                topic_rows, topic_hdr = rows, h
    finally:
        wb.close()
    if company_rows is None:
        raise ValueError("'피투자회사' 시트(회사 · 구분 열)를 찾지 못했어요. 팀 검색식 엑셀이 맞는지 확인해 주세요.")

    companies = _read_companies(company_rows, company_hdr)
    if not companies:
        if any(c.startswith(EXAMPLE) for cells in company_rows for c in cells):
            raise ValueError("템플릿에 실제 회사를 한 줄 이상 적어 주세요. 회색 (예시) 줄은 읽지 않아요.")
        raise ValueError("'피투자회사' 시트에서 회사를 하나도 읽지 못했어요.")
    out = {
        "format": FORMAT,
        "changed_on": {"피투자회사": _changed_on(company_rows)},
        "self": [], "companies": companies, "partners": [], "npl_peers": [], "hints": {},
    }
    if topic_rows is not None:
        out["changed_on"]["검색식"] = _changed_on(topic_rows)
        _read_topics(topic_rows, topic_hdr, out)
    if not out["self"]:
        out["self"] = ["유암코", "연합자산관리"]
    return out


def _read_companies(rows, hdr) -> list[dict]:
    r0, cols = hdr
    cols.update(_optional(rows, r0, "사업 내용", "사업 키워드", "Comment"))
    get = lambda cells, name: cells[cols[name]] if name in cols and cols[name] < len(cells) else ""  # noqa: E731
    out: list[dict] = []
    for cells in rows[r0 + 1:]:
        name_cell, tag = get(cells, "회사"), get(cells, "구분")
        if not name_cell or not tag:          # section titles and the legend have no 구분
            continue
        if name_cell.startswith(EXAMPLE):     # the template's sample rows
            continue
        business, comment = get(cells, "사업 내용"), get(cells, "Comment")
        keywords = _keywords(get(cells, "사업 키워드"))
        caution = ""
        if re.search(r"특정하지\s*못|확인되지\s*않", business):
            caution = "회사가 특정되지 않음"
        elif re.search(r"같은\s*이름|동명", comment):
            caution = "같은 이름의 다른 회사가 있음"
        for part in _split_top(name_cell):
            name, aliases = _name_aliases(part)
            if not name:
                continue
            out.append({"name": name, "aliases": aliases, "group": _group(tag), "tag": tag,
                        "keywords": keywords, "caution": caution, "must": [],
                        "_text": " ".join((business, get(cells, "사업 키워드"), comment))})
    return out


def _read_topics(rows, hdr, out: dict) -> None:
    r0, cols = hdr
    cols.update(_optional(rows, r0, "세부 주제"))
    companies = out["companies"]
    for cells in rows[r0 + 1:]:
        no = cells[cols["No"]] if cols["No"] < len(cells) else ""
        if not re.fullmatch(r"\d-\d{2}", no):
            continue
        title = cells[cols["세부 주제"]] if "세부 주제" in cols and cols["세부 주제"] < len(cells) else ""
        query = cells[cols["검색식"]] if cols["검색식"] < len(cells) else ""
        if title.startswith(EXAMPLE) or query.startswith(EXAMPLE):
            continue
        terms, must, exclude = _query_terms(query)
        if not terms:
            continue
        code = _topic_code(no, title)
        if code == "uamco":
            out["self"] = terms
        elif code in ("sale_portfolio", "buyout", "portfolio_other"):
            group = {"sale_portfolio": "sale", "buyout": "buyout"}.get(code, "other")
            for term in terms:
                _attach(companies, term, must, group)
        elif code in ("partners", "npl_peers"):
            _merge_names(out[code], terms, must)
        else:
            if code in _HINT_CODES or code.startswith("ind_"):
                out["hints"].setdefault(code, []).append(
                    {"terms": terms, "must": must, "exclude": exclude})


def _attach(companies: list[dict], term: str, must: list[str], group: str) -> None:
    """Link a searched name to its company: as itself, another spelling, or a
    name its row mentions. A name that matches nothing becomes a company."""
    best = None
    for c in companies:
        if any(_norm(term) == _norm(n) for n in [c["name"], *c["aliases"]]):
            best = c
            break
    if best is None:
        scored = [(SequenceMatcher(None, _norm(term), _norm(c["name"])).ratio(), c)
                  for c in companies if _similar(term, c["name"])]
        if scored:
            best = max(scored, key=lambda x: x[0])[1]
    if best is None:
        best = next((c for c in companies if term in c.get("_text", "")), None)
    if best is None:
        companies.append({"name": term, "aliases": [], "group": group, "tag": "",
                          "keywords": [], "caution": "", "must": list(must), "_text": ""})
        return
    if _norm(term) not in {_norm(n) for n in [best["name"], *best["aliases"]]}:
        best["aliases"].append(term)
    best.setdefault("searched", []).append(term)
    for m in must:
        if m not in best["must"]:
            best["must"].append(m)


def _merge_names(bucket: list[dict], terms: list[str], must: list[str]) -> None:
    """Fund managers searched under several names (다솜빛PE | 다솜빛프라이빗에쿼티)
    become one entry. Only a shared start counts: '…인베스트먼트' endings are
    common to unrelated firms."""
    for term in terms:
        hit = next((e for e in bucket if len(_shared_prefix(term, e["name"])) >= 3), None)
        if hit is None:
            bucket.append({"name": term, "aliases": [], "must": list(must)})
        elif _norm(term) != _norm(hit["name"]) and term not in hit["aliases"]:
            hit["aliases"].append(term)


def _shared_prefix(a: str, b: str) -> str:
    a2, b2 = _norm(a), _norm(b)
    n = 0
    while n < min(len(a2), len(b2)) and a2[n] == b2[n]:
        n += 1
    return a2[:n]


def _finish(data: dict) -> dict:
    """Drop parsing scratch and mark spellings the team's search left out."""
    for c in data["companies"]:
        c.pop("_text", None)
        searched = {_norm(s) for s in c.pop("searched", [])}
        # A spelling in the company sheet that the search sheet does not use
        # (e.g. one that also means something broader) is shown as a caution.
        c["unsearched"] = [a for a in c["aliases"] if searched and _norm(a) not in searched]
    return data


# --- storage -------------------------------------------------------------------

_cache: dict = {"key": None, "data": None}


def file_path() -> Path:
    return Path(settings.STATE_DIR) / "watchlist.json"


def load() -> dict | None:
    p = file_path()
    try:
        st = p.stat()
    except OSError:
        return None
    key = (str(p), st.st_mtime_ns, st.st_size)
    if _cache["key"] != key:
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            _cache.update(key=key, data=data if data.get("format") == FORMAT else None)
        except (OSError, json.JSONDecodeError, AttributeError) as e:
            logger.warning(f"관심 목록 파일을 읽지 못함: {e}")
            _cache.update(key=key, data=None)
    return _cache["data"]


def import_workbook(data: bytes, filename: str = "") -> dict:
    """Parse an uploaded workbook and keep the result. Returns summary()."""
    parsed = _finish(parse_workbook(data))
    parsed["source_name"] = Path(filename.replace("\\", "/")).name[:120] if filename else ""
    parsed["imported_at"] = datetime.now().isoformat(timespec="seconds")
    p = file_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(parsed, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(p)
    _cache.update(key=None, data=None)
    s = summary()
    logger.info(f"관심 목록 등록: 회사 {s['counts']['companies']}곳 · 운용사 {s['counts']['partners']}곳")
    return s


def clear() -> None:
    try:
        file_path().unlink()
    except FileNotFoundError:
        pass
    _cache.update(key=None, data=None)


def summary(data: dict | None = None) -> dict:
    """What the settings page shows: counts, dates and the names by group."""
    data = data if data is not None else load()
    if not data:
        return {"loaded": False}
    groups = {g: [c["name"] for c in data["companies"] if c["group"] == g] for g in GROUP_LABELS}
    return {
        "loaded": True,
        "source_name": data.get("source_name", ""),
        "imported_at": data.get("imported_at", ""),
        "changed_on": data.get("changed_on", {}),
        "counts": {"companies": len(data["companies"]), **{g: len(v) for g, v in groups.items()},
                   "partners": len(data.get("partners", [])),
                   "npl_peers": len(data.get("npl_peers", [])),
                   "cautions": sum(1 for c in data["companies"] if c.get("caution") or c.get("must"))},
        "groups": groups,
        "self": data.get("self", []),
        "partners": [p["name"] for p in data.get("partners", [])],
        "npl_peers": [p["name"] for p in data.get("npl_peers", [])],
    }


# --- what the model reads ------------------------------------------------------

_EMPTY_BLOCK = """

## 유암코 관심 목록
아직 등록되지 않았습니다 (설정 화면에서 팀 검색식 엑셀을 올리면 채워집니다).
그래서 sale_portfolio, buyout, portfolio_other, partners는 기사 본문에 유암코의 투자처나
공동 운용 파트너라고 적혀 있을 때만 쓰세요."""


def _company_line(c: dict) -> str:
    head = c["name"]
    if c["aliases"]:
        head += f" ({', '.join(c['aliases'])})"
    parts = [head]
    names = {_norm(n) for n in [c["name"], *c["aliases"]]}
    keywords = [k for k in c["keywords"] if _norm(k) not in names]
    if keywords:
        parts.append(", ".join(keywords))
    notes = []
    if c.get("must"):
        notes.append("'" + "', '".join(c["must"]) + "' 맥락일 때만")
    if c.get("caution"):
        notes.append(c["caution"])
    if c.get("unsearched"):
        notes.append(f"{', '.join(c['unsearched'])} 표기는 다른 뜻일 수 있음")
    line = "- " + " — ".join(parts)
    return line + (f" [주의: {'; '.join(notes)}]" if notes else "")


def prompt_block(toc=None) -> str:
    """The watchlist as a prompt section ("" never: an empty list says so).

    Search-word hints are shown only for headings the table of contents `toc`
    (default: the current one) has; an industry switched off on the settings
    page loses its hints with its heading.
    """
    data = load()
    if not data:
        return _EMPTY_BLOCK
    from app.services import taxonomy
    toc = toc or taxonomy.current()

    dates = ", ".join(f"{k} {v}" for k, v in data.get("changed_on", {}).items() if v)
    lines = ["", "", f"## 유암코 관심 목록 (팀 검색식 엑셀{' · ' + dates if dates else ''})",
             "회사가 기사에 나와도 주인공이 아니면 본래 주제로 분류합니다. [주의]가 붙은 회사는 그 조건이 맞을 때만 관심 목록 회사로 봅니다.",
             f"자사 [uamco]: {', '.join(data.get('self') or ['유암코'])}"]
    for group, label in (("sale", "매각 추진 피투자회사"), ("buyout", "Buy-out 피투자회사"),
                         ("other", "그 밖의 피투자회사")):
        rows = [c for c in data["companies"] if c["group"] == group]
        if rows:
            lines.append(f"{label} [{_GROUP_CODES[group]}]:")
            lines.extend(_company_line(c) for c in rows)
    for key, label in (("partners", "Co-GP 파트너 운용사"), ("npl_peers", "NPL 투자사")):
        names = data.get(key) or []
        if names:
            shown = []
            for p in names:
                s = p["name"] + (f"({', '.join(p['aliases'])})" if p["aliases"] else "")
                if p.get("must"):
                    s += f"['{', '.join(p['must'])}' 맥락일 때만]"
                shown.append(s)
            lines.append(f"{label} [{key}]: {', '.join(shown)}")
    hints: dict[str, list] = {}
    for code, groups in (data.get("hints") or {}).items():
        code = taxonomy.LEGACY_CODES.get(code, code)
        if code in toc.codes:
            hints.setdefault(code, []).extend(groups)
    if hints:
        lines.append("팀 검색식의 분류별 검색어 (+는 함께 나와야 하는 말):")
        for code in sorted(hints, key=toc.rank):
            groups = []
            for h in hints[code]:
                s = "·".join(h["terms"])
                if h["must"]:
                    s += " +" + " +".join(h["must"])
                groups.append(s)
            lines.append(f"- {code}: {' / '.join(groups)}")
    return "\n".join(lines)


# --- matching articles -----------------------------------------------------------
# The model reads the list above, but a name in a title is too important to
# leave to it: an article that names UAMCO or a listed company is kept no matter
# what the model scores (llm_classifier.recommend_articles). Names that need
# care — a [주의] company, or one searched only with +context words — count
# only when those words are in the article too.

SELF_DEFAULT = ("유암코", "연합자산관리", "UAMCO")
_HANGUL_OR_WORD = r"0-9A-Za-z\uac00-\ud7a3"
_KINDS = {  # kind → (score, label)
    "self": (3, "유암코"),
    "sale": (3, "매각 추진 피투자회사"),
    "buyout": (3, "Buy-out 피투자회사"),
    "other": (2, "피투자회사"),
    "partners": (2, "Co-GP 파트너"),
    "npl_peers": (2, "NPL 투자사"),
}


def _term_regex(term: str, bounded: bool = True) -> re.Pattern | None:
    """A name as it may be written: any spacing, any letter case. Short and
    Latin names must start a word ("SK" is not "TASK", "한빛" not "신한빛").
    Context words (`bounded=False`) may sit anywhere ("대양제지" has "제지")."""
    chars = [ch for ch in term if not ch.isspace()]
    if len(chars) < 2:
        return None
    body = r"\s*".join(re.escape(ch) for ch in chars)
    latin = all(ord(ch) < 128 for ch in chars)
    left = f"(?<![{_HANGUL_OR_WORD}])" if bounded and (latin or len(chars) <= 2) else ""
    right = r"(?![0-9A-Za-z])" if bounded and latin else ""
    return re.compile(left + body + right, re.IGNORECASE)


def _has_any(text: str, words: list[str]) -> bool:
    return any((rx := _term_regex(w, bounded=False)) is not None and rx.search(text) for w in words)


def _matchers(data: dict | None) -> list[tuple[str, str, list[re.Pattern], list[str]]]:
    """(kind, name, patterns, required words) for everything worth keeping."""
    out = []
    self_names = list(dict.fromkeys([*((data or {}).get("self") or []), *SELF_DEFAULT]))
    out.append(("self", "유암코", [p for p in map(_term_regex, self_names) if p], []))
    if not data:
        return out
    for c in data.get("companies", []):
        if c.get("caution") == "회사가 특정되지 않음":
            continue                      # nobody knows which company it is
        if c.get("caution") and not c.get("must"):
            continue                      # same name as another company, no way to tell
        skip = {_norm(a) for a in c.get("unsearched", [])}
        names = [n for n in [c["name"], *c.get("aliases", [])] if _norm(n) not in skip]
        pats = [p for p in map(_term_regex, names) if p]
        if pats:
            out.append((c["group"], c["name"], pats, list(c.get("must") or [])))
    for kind in ("partners", "npl_peers"):
        for p in data.get(kind, []):
            pats = [x for x in map(_term_regex, [p["name"], *p.get("aliases", [])]) if x]
            if pats:
                out.append((kind, p["name"], pats, list(p.get("must") or [])))
    return out


def must_picks(articles, data: dict | None = None) -> dict[str, tuple[int, str]]:
    """{article id: (score, reason)} for articles that name UAMCO or a listed
    company in their title or summary. Works without a watchlist too (UAMCO only)."""
    data = load() if data is None else data
    matchers = _matchers(data)
    out: dict[str, tuple[int, str]] = {}
    for a in articles:
        text = f"{a.title} {a.summary or ''}"
        best: tuple[int, str] | None = None
        for kind, name, pats, must in matchers:
            if not any(p.search(text) for p in pats):
                continue
            if must and not _has_any(text, must):
                continue
            score, label = _KINDS[kind]
            reason = label if kind == "self" else f"{label}: {name}"
            if best is None or score > best[0]:
                best = (score, reason)
        if best:
            out[a.id] = best
    return out
