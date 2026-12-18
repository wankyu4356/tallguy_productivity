"""A blank watchlist workbook to fill in, in the shape watchlist.parse_workbook reads.

Built on request instead of shipped as a file: the headings come from the
current table of contents and industry catalog, and every company in it is a
made-up example marked "(예시)", which the reader skips. Nothing from the
team's own workbook is in here.
"""
from __future__ import annotations

import io
from datetime import date

from app.services import taxonomy

EXAMPLE = "(예시)"
TAGS = ("TFT", "B", "B-", "기타")
BLANK_ROWS = 60

# Topic number → heading: one row per heading the app reads or the team searches.
# Category 2 is read by its title (company groups, "업종 ..."), so it is built
# from the catalog below.
_TOPICS = (
    ("1-01", "uamco"), ("1-02", "sale_portfolio"), ("1-03", "sale_market"),
    ("3-01", "distress"), ("3-03", "insolvency"), ("3-04", "cr_deal"), ("3-08", "pf"),
    ("3-10", "industry_cr"), ("3-11", "npl"),
    ("4-01", "law_cr"), ("4-04", "law_market"),
    ("5-01", "pe_deal"), ("5-02", "sale_process"), ("5-04", "closing"), ("5-05", "mezz"),
    ("5-06", "exit"),
    ("6-01", "partners"), ("6-04", "npl_peers"), ("6-05", "cr_funds"),
)
# What the app does with a topic's search terms (the rest only serve the
# team's own news searches).
_USE = {
    "uamco": "유암코 이름", "sale_portfolio": "회사 이름", "buyout": "회사 이름",
    "portfolio_other": "회사 이름", "partners": "운용사 이름", "npl_peers": "투자사 이름",
    "sale_market": "분류 참고어", "cr_funds": "분류 참고어",
}
_PREFILLED = {"uamco": "유암코 | 연합자산관리 | UAMCO"}

INK, INK_2, INK_3 = "2B2118", "5C4A3A", "7E6C59"
CLAY, CLAY_SOFT, LEAF, SUN, SKY = "D97757", "FBE6DA", "3E8E4F", "E9B949", "49B6E5"
PAPER, LINE = "FBF6EC", "E3D5BE"


def _topic_rows(toc: taxonomy.Toc) -> list[tuple[str, str, str, str]]:
    """(No, 세부 주제, 네이버 검색식, 앱에서 쓰는 곳) for every heading."""
    leaf = lambda code: toc.path_of(code).rsplit(" > ", 1)[-1]   # noqa: E731
    rows = []
    for no, code in _TOPICS:
        if code in toc.codes:
            rows.append((no, leaf(code), _PREFILLED.get(code, ""), _USE.get(code, "")))
        if no == "1-03":           # category 2 sits between 1 and 3
            rows.append(("2-01", "Buy-out 피투자회사", "", _USE["buyout"]))
            rows.append(("2-02", "기타 피투자회사", "", _USE["portfolio_other"]))
            for i, ind in enumerate(toc.industries, start=3):
                rows.append((f"2-{i:02d}", f"업종 {ind.name}", "", "업종 참고어"))
    return rows


def build(today: date | None = None) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.worksheet.datavalidation import DataValidation

    today = today or date.today()
    toc = taxonomy.current()
    wb = Workbook()

    font = lambda **k: Font(name="맑은 고딕", **{"size": 10, "color": INK, **k})   # noqa: E731
    fill = lambda c: PatternFill("solid", start_color=c, end_color=c)             # noqa: E731
    thin = Side(style="thin", color=LINE)
    box = Border(left=thin, right=thin, top=thin, bottom=thin)
    wrap = Alignment(wrap_text=True, vertical="top")
    mid = Alignment(vertical="center")

    def title(ws, text: str, sub: str, width: int):
        ws["A1"] = text
        ws["A1"].font = font(size=16, bold=True)
        ws["A2"] = sub
        ws["A2"].font = font(color=INK_3)
        ws.row_dimensions[1].height = 28
        for c in range(1, width + 1):
            ws.cell(row=1, column=c).fill = fill(PAPER)
            ws.cell(row=2, column=c).fill = fill(PAPER)

    def header(ws, row: int, names: list[str], color: str = CLAY):
        for c, name in enumerate(names, start=1):
            cell = ws.cell(row=row, column=c, value=name)
            cell.font = font(bold=True, color="FFFFFF")
            cell.fill = fill(color)
            cell.alignment = mid
            cell.border = box
        ws.row_dimensions[row].height = 22

    def line(ws, row: int, values, example: bool = False, height: float | None = None):
        for c, v in enumerate(values, start=1):
            cell = ws.cell(row=row, column=c, value=v if v != "" else None)
            cell.font = font(color=INK_3, italic=True) if example else font()
            if example:
                cell.fill = fill(PAPER)
            cell.alignment = wrap
            cell.border = box
        if height:
            ws.row_dimensions[row].height = height

    # --- 사용법 ---------------------------------------------------------------
    ws = wb.active
    ws.title = "사용법"
    ws.sheet_properties.tabColor = SUN
    ws.column_dimensions["A"].width = 6
    ws.column_dimensions["B"].width = 22
    ws.column_dimensions["C"].width = 92
    title(ws, "뉴스 클리핑 관심 목록", "이 파일을 채워 News Clipper 설정 → 4단계(관심 목록)에 올리면, "
          "피투자회사·매각 추진 회사·협업 운용사 기사를 이름으로 알아보고 목차에 맞게 나눠요.", 3)
    ws.merge_cells("A2:C2")
    ws["A2"].alignment = Alignment(wrap_text=True, vertical="top")
    ws.row_dimensions[2].height = 30
    header(ws, 4, ["", "할 일", "이렇게 적어요"])
    steps = [
        ("1", "'피투자회사' 시트", "회사 하나에 한 줄. 영문명·약칭은 괄호 안에 적어요 → 한빛정밀 (HB정밀). "
         "한 칸에 여러 회사를 쉼표로 적어도 돼요."),
        ("2", "구분", "TFT = 매각 추진 · B = Buy-out · B- = Buy-out(공동 GP 동의 필요) · 기타 = 그 밖의 피투자회사. "
         "칸을 누르면 목록에서 고를 수 있어요."),
        ("3", "사업 내용 · 키워드", "같은 이름의 다른 회사와 헷갈리지 않게 업종 단어를 쉼표로 적어요(최대 5개). "
         "회사를 특정하기 어려우면 사업 내용에 '특정하지 못함'이라고 적어 두면 이름만으로 고르지 않아요."),
        ("4", "'검색식' 시트", "주제마다 네이버 검색식을 적어요. 비워 둔 주제는 건너뛰어요. "
         "'앱에서 쓰는 곳'이 적힌 주제는 클리핑 분류에도 쓰여요."),
        ("5", "검색식 쓰는 법", 'A | B = A 또는 B · "A B" = 붙여 쓴 말 · +말 = 꼭 들어가야 함 · -말 = 들어가면 제외. '
         '예: 한빛정밀 | "HB 정밀" +부품 -게임'),
        ("6", "주제 더 쓰기", "같은 주제에 줄을 더 쓰려면 번호를 이어 가요(예: 1-04, 1-05). "
         "2번대는 'Buy-out', '기타', '업종 ○○'처럼 제목으로 구분해요."),
        ("7", "회색 (예시) 줄", "읽지 않아요. 지우거나 그대로 둬도 돼요."),
        ("8", "올리기", "저장한 뒤 설정 → 4단계에 끌어다 놓아요. 엑셀은 이 PC에만 남고, 회사 이름과 키워드만 "
         "분류할 때 Claude에게 보내요."),
    ]
    for r, step in enumerate(steps, start=5):
        line(ws, r, step, height=32)
        ws.cell(row=r, column=1).alignment = Alignment(horizontal="center", vertical="top")
        ws.cell(row=r, column=2).font = font(bold=True)
    ws.freeze_panes = "A5"

    # --- 피투자회사 -------------------------------------------------------------
    ws = wb.create_sheet("피투자회사")
    ws.sheet_properties.tabColor = CLAY
    for col, width in zip("ABCDE", (30, 10, 36, 30, 36)):
        ws.column_dimensions[col].width = width
    title(ws, "피투자회사", f"Last changed on: {today:%Y-%m-%d}", 5)
    header(ws, 4, ["회사", "구분", "사업 내용", "사업 키워드", "Comment"])
    examples = [
        (f"{EXAMPLE} 한빛정밀 (HB정밀)", "TFT", "자동차 부품을 만드는 회사", "자동차 부품, 정밀가공", "매각 주관사 선정 단계"),
        (f"{EXAMPLE} 누리푸드", "B", "간편식 제조", "간편식, 냉동식품", ""),
        (f"{EXAMPLE} 가온테크", "B-", "반도체 세정 장비", "반도체 장비, 세정", "같은 이름의 다른 회사가 있음"),
        (f"{EXAMPLE} 다솜물산, 다솜로지스", "기타", "무역·물류", "무역, 물류", ""),
    ]
    for r, values in enumerate(examples, start=5):
        line(ws, r, values, example=True)
    first, last = 5 + len(examples), 5 + len(examples) + BLANK_ROWS - 1
    for r in range(first, last + 1):
        line(ws, r, ["", "", "", "", ""])
    tags = DataValidation(type="list", formula1='"' + ",".join(TAGS) + '"', allow_blank=True,
                          showErrorMessage=True, errorTitle="구분",
                          error="TFT, B, B-, 기타 중에서 골라 주세요.",
                          promptTitle="구분", prompt="TFT 매각 추진 · B Buy-out · B- 공동 GP 동의 · 기타")
    tags.showInputMessage = True
    ws.add_data_validation(tags)
    tags.add(f"B5:B{last}")
    ws.freeze_panes = "A5"
    ws.auto_filter.ref = f"A4:E{last}"

    # --- 검색식 -----------------------------------------------------------------
    ws = wb.create_sheet("검색식")
    ws.sheet_properties.tabColor = LEAF
    for col, width in zip("ABCD", (10, 30, 64, 16)):
        ws.column_dimensions[col].width = width
    title(ws, "검색식", f"Last changed on: {today:%Y-%m-%d}", 4)
    header(ws, 4, ["No", "세부 주제", "네이버 검색식", "앱에서 쓰는 곳"], color=LEAF)
    line(ws, 5, [f"{EXAMPLE} 2-01", "Buy-out 피투자회사", '누리푸드 | "가온 테크" +반도체 -게임', "회사 이름"],
         example=True)
    line(ws, 6, [f"{EXAMPLE} 6-01", "협업 운용사", "다솜빛PE | 한결파트너스", "운용사 이름"], example=True)
    row = 7
    for no, topic, query, use in _topic_rows(toc):
        line(ws, row, [no, topic, query, use])
        if use:
            ws.cell(row=row, column=4).font = font(color=LEAF, bold=True)
        row += 1
    for r in range(row, row + 20):
        line(ws, r, ["", "", "", ""])
    ws.freeze_panes = "A5"

    wb.active = 0
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
