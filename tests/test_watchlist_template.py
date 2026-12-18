"""The downloadable watchlist template: readable by the importer, examples ignored."""
import io

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app import main
from app.services import taxonomy, watchlist, watchlist_template


def _filled(**cells) -> bytes:
    wb = load_workbook(io.BytesIO(watchlist_template.build()))
    for ref, value in cells.items():
        sheet, _, addr = ref.partition("__")
        wb[sheet][addr] = value
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_the_blank_template_asks_for_a_real_company():
    with pytest.raises(ValueError, match="실제 회사를 한 줄 이상"):
        watchlist.parse_workbook(watchlist_template.build())


def test_a_filled_template_is_read_and_its_examples_are_not():
    wb = load_workbook(io.BytesIO(watchlist_template.build()))
    first_blank = next(r for r in range(5, 100) if not wb["피투자회사"].cell(row=r, column=1).value)
    no_row = next(r for r in range(5, 200) if wb["검색식"].cell(row=r, column=1).value == "2-01")
    data = _filled(**{
        f"피투자회사__A{first_blank}": "서진정공 (SJ정공)", f"피투자회사__B{first_blank}": "TFT",
        f"피투자회사__D{first_blank}": "공작기계, 정밀가공",
        f"검색식__C{no_row}": "서진정공 | 미래바이오",
    })
    out = watchlist.parse_workbook(data)
    names = {c["name"]: c for c in out["companies"]}
    assert set(names) == {"서진정공", "미래바이오"}
    assert names["서진정공"]["aliases"] == ["SJ정공"] and names["서진정공"]["group"] == "sale"
    assert names["미래바이오"]["group"] == "buyout"
    assert out["self"] == ["유암코", "연합자산관리", "UAMCO"]
    assert out["partners"] == []                 # the example operators are not read
    text = str(out)
    for sample in ("한빛정밀", "누리푸드", "가온테크", "다솜", "한결파트너스"):
        assert sample not in text


def test_the_sheets_guide_the_person_filling_it_in():
    wb = load_workbook(io.BytesIO(watchlist_template.build()))
    assert wb.sheetnames == ["사용법", "피투자회사", "검색식"] and wb.active.title == "사용법"
    ws = wb["피투자회사"]
    assert [ws.cell(row=4, column=c).value for c in range(1, 6)] == ["회사", "구분", "사업 내용", "사업 키워드", "Comment"]
    dv = ws.data_validations.dataValidation
    assert dv and dv[0].formula1 == '"TFT,B,B-,기타"' and "B5:B" in str(dv[0].sqref)
    topics = [wb["검색식"].cell(row=r, column=2).value for r in range(7, 80)]
    for ind in taxonomy.current().industries:
        assert f"업종 {ind.name}" in topics
    assert "유암코" in topics and "Co-GP 파트너 운용사" in topics


def test_the_template_downloads():
    r = TestClient(main.app).get("/api/setup/watchlist/template")
    assert r.status_code == 200 and r.content.startswith(b"PK")
    assert "spreadsheetml" in r.headers["content-type"]
    assert "filename*=UTF-8''" in r.headers["content-disposition"]
