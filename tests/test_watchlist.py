"""The team watchlist: read from the search-query workbook the user uploads,
kept on their PC, and handed to the model. Every name here is made up — the
real workbook is internal and never belongs in this repository."""
import io
import json
import re
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook

from app import main
from app.models.schemas import ArticleInfo, ArticleWithContent
from app.services import eval_store, llm_classifier as lc, llm_usage, watchlist

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _workbook(companies=True, topics=True) -> bytes:
    wb = Workbook()
    wb.remove(wb.active)
    if companies:
        ws = wb.create_sheet("피투자회사")
        ws.append(["Last changed on: 2026-12-01"])
        ws.append([])
        ws.append(["회사", "구분", "사업 내용", "사업 키워드", "관리팀", "Comment"])
        ws.append(["■ 매각 추진"])                                    # a section title: no 구분
        ws.append(["한빛정밀", "TFT", "정밀 부품 제조", "정밀가공, 금형", "1팀", None])
        ws.append(["가온소재 (GO소재), 다온소재", "B", "2차전지 소재",
                   "양극재(전구체 포함), 전구체", "2팀", None])
        ws.append(["나래푸드", "B-", "식품 제조", "가공식품", "2팀", "같은 이름의 다른 회사가 있음"])
        ws.append(["미르테크", "대부", "회사를 특정하지 못함", None, None, None])
        ws.append(["솔빛에너지", "-", "태양광 모듈", "태양광", None, "자회사 솔빛모듈 포함"])
        ws.append(["B: Buy-out, TFT: 매각 추진"])                     # the legend: no 구분
    if topics:
        ws = wb.create_sheet("검색식")
        ws.append(["Last changed on: 2026-12-10"])
        ws.append(["No", "세부 주제", "네이버 검색식"])
        for row in (
            ("1-01", "유암코", "유암코 | 연합자산관리"),
            ("1-02", "매각 추진 피투자회사", '"한빛정밀" | 한빛정밀공업'),
            ("1-03", "원매자 동향", '"정밀가공 업황" | "금형 수주"'),
            ("2-01", "Buy-out 피투자회사", "가온소재 | 다온 소재"),
            ("2-02", "Buy-out 피투자회사 (동명 주의)", "나래푸드 +식품"),
            ("2-03", "기타 피투자회사", "미르테크 | 새온바이오 | 솔빛모듈"),
            ("2-04", "업종 반도체", '"반도체 패키징" | 웨이퍼 +수주'),
            ("2-05", "업종 신소재", '"신소재 업황"'),
            ("3-01", "부실 징후", '"신용등급 하향"'),
            ("6-01", "Co-GP 파트너", "다솜빛PE | 다솜빛프라이빗에쿼티 | 노을인베스트먼트"),
            ("6-02", "Co-GP 파트너", "보람인베스트먼트"),
            ("6-04", "NPL 투자사", "하늘F&I | 하늘F&I대부"),
            ("6-05", "구조조정 펀드", '"기업구조혁신펀드"'),
            ("비고", "", ""),
        ):
            ws.append(list(row))
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _company(data, name):
    return next(c for c in data["companies"] if c["name"] == name)


# --- reading the workbook -------------------------------------------------------

def test_companies_are_grouped_by_their_tag():
    data = watchlist._finish(watchlist.parse_workbook(_workbook()))
    s = watchlist.summary(data)
    assert s["groups"] == {"sale": ["한빛정밀"],
                           "buyout": ["가온소재", "다온소재", "나래푸드"],
                           "other": ["미르테크", "솔빛에너지", "새온바이오"]}
    assert s["self"] == ["유암코", "연합자산관리"]
    assert s["changed_on"] == {"피투자회사": "2026-12-01", "검색식": "2026-12-10"}
    # One row naming two companies gives two entries with the row's keywords.
    assert _company(data, "다온소재")["keywords"] == ["양극재", "전구체"]


def test_searched_names_join_the_company_they_mean():
    data = watchlist._finish(watchlist.parse_workbook(_workbook()))
    # A longer spelling of a known company, and a name its row mentions.
    assert _company(data, "한빛정밀")["aliases"] == ["한빛정밀공업"]
    assert _company(data, "솔빛에너지")["aliases"] == ["솔빛모듈"]
    # A spacing difference is the same name, not a new alias.
    assert _company(data, "다온소재")["aliases"] == []
    # A name that matches nobody becomes a company of the topic's group.
    assert _company(data, "새온바이오")["group"] == "other"


def test_doubtful_names_carry_a_caution():
    data = watchlist._finish(watchlist.parse_workbook(_workbook()))
    assert _company(data, "나래푸드")["must"] == ["식품"]
    assert _company(data, "나래푸드")["caution"] == "같은 이름의 다른 회사가 있음"
    assert _company(data, "미르테크")["caution"] == "회사가 특정되지 않음"
    # A spelling in the company sheet that the team never searches for.
    assert _company(data, "가온소재")["unsearched"] == ["GO소재"]


def test_fund_managers_merge_only_on_a_shared_name():
    data = watchlist.parse_workbook(_workbook())
    assert [(p["name"], p["aliases"]) for p in data["partners"]] == [
        ("다솜빛PE", ["다솜빛프라이빗에쿼티"]),
        ("노을인베스트먼트", []),          # same ending, different firm
        ("보람인베스트먼트", []),
    ]
    assert [(p["name"], p["aliases"]) for p in data["npl_peers"]] == [("하늘F&I", ["하늘F&I대부"])]


@pytest.mark.parametrize("query, expected", [
    ("유암코 | 연합자산관리", (["유암코", "연합자산관리"], [], [])),
    # A space joins words (Naver reads it as "and"); | separates alternatives.
    ('"반도체 패키징" 수주 | 웨이퍼', (["반도체 패키징 수주", "웨이퍼"], [], [])),
    ("나래푸드 +식품 -“나래푸드 카페”", (["나래푸드"], ["식품"], ["나래푸드 카페"])),
    ("| A || - B |", (["A", "B"], [], [])),
    ("", ([], [], [])),
])
def test_naver_query_syntax(query, expected):
    assert watchlist._query_terms(query) == expected


def test_topic_terms_become_hints_by_kind():
    hints = watchlist.parse_workbook(_workbook())["hints"]
    assert set(hints) == {"sale_market", "ind_semi", "ind_etc", "cr_funds"}
    assert hints["ind_semi"] == [{"terms": ["반도체 패키징", "웨이퍼"], "must": ["수주"], "exclude": []}]
    # Topics of the team's restructuring, law and M&A categories are not kept.
    assert "신용등급 하향" not in str(hints)


def test_the_company_sheet_alone_is_enough():
    data = watchlist.parse_workbook(_workbook(topics=False))
    assert len(data["companies"]) == 6 and data["partners"] == []
    assert data["self"] == ["유암코", "연합자산관리"]


@pytest.mark.parametrize("data, message", [
    (b"plain text", "엑셀(.xlsx) 파일이 아니에요"),
    (b"PK\x03\x04 not really a workbook", "엑셀 파일을 열 수 없어요"),
    (b"PK" + b"0" * watchlist.MAX_BYTES, "파일이 너무 커요"),
])
def test_files_that_are_not_the_workbook_are_refused(data, message):
    with pytest.raises(ValueError, match=re.escape(message)):
        watchlist.parse_workbook(data)


def test_a_workbook_without_the_company_sheet_is_refused():
    with pytest.raises(ValueError, match="피투자회사"):
        watchlist.parse_workbook(_workbook(companies=False))


# --- keeping it on this PC --------------------------------------------------------

def test_import_keeps_only_the_parsed_list_and_clear_removes_it():
    s = watchlist.import_workbook(_workbook(), "C:\\Users\\me\\검색식_20261217.xlsx")
    assert s["loaded"] and s["source_name"] == "검색식_20261217.xlsx"
    assert s["counts"] == {"companies": 7, "sale": 1, "buyout": 3, "other": 3,
                           "partners": 3, "npl_peers": 1, "cautions": 2}
    saved = json.loads(watchlist.file_path().read_text(encoding="utf-8"))
    assert saved["format"] == watchlist.FORMAT and "_text" not in saved["companies"][0]
    watchlist.clear()
    assert watchlist.summary() == {"loaded": False}
    watchlist.clear()                                  # twice is fine


def test_a_damaged_file_reads_as_no_list():
    p = watchlist.file_path()
    p.write_text("{not json", encoding="utf-8")
    assert watchlist.load() is None
    p.write_text(json.dumps({"format": 999, "companies": []}), encoding="utf-8")
    assert watchlist.load() is None


# --- what the model reads -------------------------------------------------------

def test_prompt_block_lists_groups_cautions_and_hints():
    watchlist.import_workbook(_workbook(), "x.xlsx")
    block = watchlist.prompt_block()
    assert "## 유암코 관심 목록 (팀 검색식 엑셀 · 피투자회사 2026-12-01, 검색식 2026-12-10)" in block
    assert "자사: 유암코, 연합자산관리" in block
    assert "매각 추진 피투자회사:\n- 한빛정밀 (한빛정밀공업) — 정밀가공, 금형" in block
    assert "- 가온소재 (GO소재) — 양극재, 전구체 [주의: GO소재 표기는 다른 뜻일 수 있음]" in block
    assert "- 나래푸드 — 가공식품 [주의: '식품' 맥락일 때만; 같은 이름의 다른 회사가 있음]" in block
    assert "- 미르테크 [주의: 회사가 특정되지 않음]" in block
    assert "Co-GP 파트너 운용사: 다솜빛PE(다솜빛프라이빗에쿼티), 노을인베스트먼트, 보람인베스트먼트" in block
    assert "NPL 투자사: 하늘F&I(하늘F&I대부)" in block
    hint_lines = block.split("팀 검색식의 검색어", 1)[1].splitlines()[1:]
    assert hint_lines == ["- 매각 추진 회사의 원매자 후보·업황: 정밀가공 업황·금형 수주",
                          "- 구조조정 펀드: 기업구조혁신펀드",
                          "- ind_semi: 반도체 패키징·웨이퍼 +수주", "- ind_etc: 신소재 업황"]
    # The heading codes of the report are the classification rules' business, not the list's.
    for code in ("deal", "exit", "bank", "[sale", "[uamco"):
        assert code not in block


def test_without_a_list_the_model_is_told_to_rely_on_the_article():
    block = watchlist.prompt_block()
    assert "아직 등록되지 않았습니다" in block and "관심 목록 회사로 봅니다" in block


class _Stub:
    def __init__(self, reply):
        self.reply, self.calls = reply, []

    async def create(self, **kw):
        self.calls.append(kw)
        return SimpleNamespace(
            content=[SimpleNamespace(type="text", text=json.dumps(self.reply))], stop_reason="end_turn",
            usage=SimpleNamespace(input_tokens=10, output_tokens=5,
                                  cache_read_input_tokens=0, cache_creation_input_tokens=0))


@pytest.fixture
def stub(monkeypatch, tmp_path):
    monkeypatch.setattr(lc, "_UNSUPPORTED", {})
    monkeypatch.setattr(lc.settings, "ANTHROPIC_API_KEY", "test")
    monkeypatch.setattr(lc, "_learned", lambda kind, toc=None: "")
    monkeypatch.setattr(eval_store, "eval_dir", lambda: tmp_path)
    llm_usage.start_run(0)

    def install(reply):
        s = _Stub(reply)
        monkeypatch.setattr(lc, "_get_async_client", lambda: SimpleNamespace(messages=s))
        return s
    return install


async def test_both_model_calls_read_the_list_from_the_cached_system_prompt(stub):
    watchlist.import_workbook(_workbook(), "x.xlsx")
    s = stub({"items": [{"n": 1, "c": "exit", "t": 1}]})
    arts = [ArticleWithContent(info=ArticleInfo(id="a1", title="한빛정밀 매각 본입찰", url="https://x/1",
                                                category="Deal"), content="본문")]
    result = await lc.classify_articles(arts)
    assert result.categories[1].name == "투자회수" and result.categories[1].articles == ["a1"]
    system = s.calls[0]["system"]
    assert system[-1]["cache_control"] == {"type": "ephemeral"}
    assert "- 한빛정밀 (한빛정밀공업)" in system[0]["text"]

    s = stub({"picks": []})
    await lc.recommend_articles([a.info for a in arts])
    assert "- 한빛정밀 (한빛정밀공업)" in s.calls[0]["system"][0]["text"]


# --- the settings page's API -----------------------------------------------------

def test_upload_show_and_delete_through_the_api():
    client = TestClient(main.app)
    assert client.get("/api/setup/watchlist").json() == {"ok": True, "loaded": False}

    r = client.post("/api/setup/watchlist", files={"file": ("검색식.xlsx", _workbook(), XLSX)})
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] and body["counts"]["companies"] == 7 and body["source_name"] == "검색식.xlsx"
    assert client.get("/api/setup/watchlist").json()["groups"]["sale"] == ["한빛정밀"]

    bad = client.post("/api/setup/watchlist", files={"file": ("메모.xlsx", b"hello", XLSX)})
    assert bad.status_code == 400 and "엑셀(.xlsx) 파일이 아니에요" in bad.json()["message"]
    # A refused upload leaves the saved list alone.
    assert client.get("/api/setup/watchlist").json()["loaded"] is True

    assert client.delete("/api/setup/watchlist").json() == {"ok": True, "loaded": False}
