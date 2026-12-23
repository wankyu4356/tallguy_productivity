"""The report's cover, paper colour and fonts.

Covers: the cover page itself, how the merged PDF is put together around it
(page numbers, links, bookmarks, fallback without a cover), the ivory paper
laid over article pages, the Word background, the serif fallback, and the
build step that converts Anthropic Serif for the exe.
"""
import io
import zipfile
from pathlib import Path

import pytest
from docx import Document
from docx.oxml.ns import qn
from pypdf import PdfReader
from reportlab.pdfgen.canvas import Canvas

from app.models.schemas import ArticleInfo, ArticleWithContent, ClassifiedOutput
from app.services import brand_fonts, report_cover, report_fonts, taxonomy
from app.services.docx_generator import generate_docx
from app.services.pdf_merger import merge_pdfs

ROOT = Path(__file__).resolve().parent.parent
PAPER_FILL = b".960784 .956863 .929412 rg"     # #F5F4ED as reportlab writes it


def _text(pdf: bytes, page: int = 0) -> str:
    return PdfReader(io.BytesIO(pdf)).pages[page].extract_text()


# ---------------------------------------------------------------------------
# Cover
# ---------------------------------------------------------------------------

def test_cover_is_one_page_with_headline_sections_and_counts():
    pdf = report_cover.render(report_cover.Cover(
        date_str="2026.12.18", total=45, pages=128,
        sections=[("인수/투자유치", 3), ("포트폴리오 산업별 동향", 0)]))
    assert len(PdfReader(io.BytesIO(pdf)).pages) == 1
    flat = _text(pdf).replace(" ", "")
    for piece in ("2026년12월18일금요일", "더벨뉴스클리핑", "DailyNews", "Clipping",
                  "45건·128쪽", "01인수/투자유치3", "02포트폴리오산업별동향—"):
        assert piece in flat, piece


def test_cover_draws_the_same_picture_for_the_same_day():
    def stream(date: str) -> bytes:
        pdf = report_cover.render(report_cover.Cover(date_str=date, total=1))
        return PdfReader(io.BytesIO(pdf)).pages[0].get_contents().get_data()

    assert stream("2026.12.18") == stream("2026.12.18")
    assert stream("2026.12.18") != stream("2026.12.21")


def test_white_cover_leaves_out_the_paper_colour():
    def stream(paper: bool) -> bytes:
        pdf = report_cover.render(report_cover.Cover(date_str="2026.12.18", total=1, paper=paper))
        return PdfReader(io.BytesIO(pdf)).pages[0].get_contents().get_data()

    assert PAPER_FILL in stream(True)
    assert PAPER_FILL not in stream(False)


def test_cover_copes_with_no_sections_and_odd_dates():
    pdf = report_cover.render(report_cover.Cover(date_str="오늘", total=0))
    flat = _text(pdf).replace(" ", "")
    assert "오늘" in flat and "분류없이모은기사입니다." in flat
    assert report_cover.date_label("2026-12-18", long=False) == "2026.12.18 금요일"


def test_sections_count_only_articles_in_the_report():
    tree = taxonomy.empty_tree()
    slot = taxonomy.slots(tree)
    slot["deal"] += ["a1", "a2"]
    slot["ind_semi"] += ["a3"]
    result = ClassifiedOutput(categories=tree, article_order=["a1", "a2", "a3"])
    counts = dict(report_cover.sections(result, {"a1", "a3"}))
    assert counts["인수/투자유치"] == 1 and counts["포트폴리오 산업별 동향"] == 1
    assert sum(counts.values()) == 2 and len(counts) == len(tree) == 7


# ---------------------------------------------------------------------------
# Merged PDF
# ---------------------------------------------------------------------------

def _article_pdf(path: Path, pages: int) -> Path:
    c = Canvas(str(path))
    for n in range(pages):
        c.setFont("Helvetica", 12)
        c.drawString(72, 720, f"Sample article body text for page {n + 1} of {path.stem}.")
        c.showPage()
    c.save()
    return path


def _report(tmp_path: Path, pages: dict[str, int]):
    tree = taxonomy.empty_tree()
    slot = taxonomy.slots(tree)
    codes = ["deal", "exit", "ind_semi"]           # reading order
    arts = []
    for (aid, count), code in zip(pages.items(), codes):
        slot[code].append(aid)
        arts.append(ArticleWithContent(
            info=ArticleInfo(id=aid, title=f"기사 {aid}", url=f"https://x/{aid}", category="Deal"),
            pdf_path=str(_article_pdf(tmp_path / f"{aid}.pdf", count))))
    return ClassifiedOutput(categories=tree, article_order=list(pages)), arts


def _outline(reader: PdfReader) -> list[tuple[str, int]]:
    return [(item.title, reader.get_destination_page_number(item)) for item in reader.outline]


def _link_targets(reader: PdfReader, page: int) -> list[int]:
    index = {p.indirect_reference.idnum: i for i, p in enumerate(reader.pages)}
    return [index[a.get_object()["/Dest"][0].idnum] for a in reader.pages[page].get("/Annots", [])]


def _blend_modes(page) -> set[str]:
    states = page["/Resources"].get("/ExtGState", {})
    return {str(s.get_object().get("/BM")) for s in states.values()}


def test_merged_report_puts_cover_and_contents_before_the_articles(tmp_path):
    result, arts = _report(tmp_path, {"a1": 1, "a2": 2, "a3": 1})
    out = merge_pdfs(result, arts, tmp_path / "합본.pdf", date_str="2026.12.18")
    reader = PdfReader(str(out))
    assert len(reader.pages) == 1 + 1 + 4
    assert _outline(reader) == [("표지", 0), ("목차", 1), ("기사 a1", 2), ("기사 a2", 3), ("기사 a3", 5)]
    assert _link_targets(reader, 1) == [2, 3, 5]
    # Printed page numbers count the cover: a1 starts on page 3.
    contents = reader.pages[1].extract_text().replace(" ", "")
    assert "기사a13" in contents and "기사a24" in contents and "기사a36" in contents
    cover = reader.pages[0].extract_text().replace(" ", "")
    assert "3건·6쪽" in cover


def test_paper_goes_over_article_pages_and_not_into_the_article_files(tmp_path):
    result, arts = _report(tmp_path, {"a1": 1, "a2": 1})
    before = Path(arts[0].pdf_path).read_bytes()
    reader = PdfReader(str(merge_pdfs(result, arts, tmp_path / "합본.pdf", date_str="2026.12.18")))
    assert "/Multiply" in _blend_modes(reader.pages[2])
    assert PAPER_FILL in reader.pages[0].get_contents().get_data()
    assert PAPER_FILL in reader.pages[1].get_contents().get_data()
    assert Path(arts[0].pdf_path).read_bytes() == before


def test_white_report_has_no_paper_anywhere(tmp_path):
    result, arts = _report(tmp_path, {"a1": 1})
    reader = PdfReader(str(merge_pdfs(result, arts, tmp_path / "합본.pdf",
                                      date_str="2026.12.18", paper=False)))
    assert "/Multiply" not in _blend_modes(reader.pages[2])
    for page in reader.pages[:2]:
        assert PAPER_FILL not in page.get_contents().get_data()


def test_report_is_still_made_when_the_cover_fails(tmp_path, monkeypatch):
    def broken(_cover):
        raise RuntimeError("no cover today")

    monkeypatch.setattr(report_cover, "render", broken)
    result, arts = _report(tmp_path, {"a1": 1, "a2": 1})
    reader = PdfReader(str(merge_pdfs(result, arts, tmp_path / "합본.pdf", date_str="2026.12.18")))
    assert len(reader.pages) == 3
    assert _outline(reader) == [("목차", 0), ("기사 a1", 1), ("기사 a2", 2)]
    assert _link_targets(reader, 0) == [1, 2]
    contents = reader.pages[0].extract_text().replace(" ", "")
    assert "기사a12" in contents and "기사a23" in contents


# ---------------------------------------------------------------------------
# Word
# ---------------------------------------------------------------------------

def _background(path: Path):
    return Document(str(path)).element.find(qn("w:background"))


def test_word_contents_take_the_paper_colour_only_when_asked(tmp_path):
    result, arts = _report(tmp_path, {"a1": 1})
    on = _background(generate_docx(result, arts, tmp_path / "on.docx", "2026-12-18"))
    off = _background(generate_docx(result, arts, tmp_path / "off.docx", "2026-12-18", paper=False))
    assert on is not None and on.get(qn("w:color")) == "F5F4ED"
    assert off is None


# ---------------------------------------------------------------------------
# Fonts
# ---------------------------------------------------------------------------

def _fake_static(tmp_path: Path, brand: bool) -> Path:
    base = tmp_path / "static" / "fonts"
    (base / "serif").mkdir(parents=True)
    (base / "brand").mkdir()
    for _role, (brand_file, fallback_file) in report_fonts._FILES.items():
        (base / "serif" / fallback_file).write_bytes(b"x")
        if brand:
            (base / "brand" / brand_file).write_bytes(b"x")
    return base


@pytest.mark.parametrize("brand, expected", [(False, "Newsreader"), (True, "Anthropic Serif")])
def test_report_fonts_prefer_the_brand_serif_when_the_build_has_it(tmp_path, monkeypatch, brand, expected):
    base = _fake_static(tmp_path, brand)
    registered = []
    monkeypatch.setattr(report_fonts, "resource_path", lambda *parts: base / parts[-1])
    monkeypatch.setattr(brand_fonts, "bundled", lambda: base / "brand")
    monkeypatch.setattr(report_fonts, "_register", lambda name, path: registered.append(name) or True)
    report_fonts.reset()
    try:
        fonts = report_fonts.get()
    finally:
        report_fonts.reset()
    assert fonts.serif_name == expected
    prefix = "AnthropicSerif-" if brand else "Newsreader"
    assert all(name.startswith(prefix) for name in (fonts.display, fonts.text, fonts.text_medium))
    assert registered == [fonts.display, fonts.text, fonts.text_medium]


def test_bundled_newsreader_is_used_without_the_brand_files(tmp_path, monkeypatch):
    monkeypatch.setattr(brand_fonts, "bundled", lambda: tmp_path / "none")
    report_fonts.reset()
    try:
        fonts = report_fonts.get()
        pdf = report_cover.render(report_cover.Cover(date_str="2026.12.18", total=1))
    finally:
        report_fonts.reset()
    assert fonts.display == "NewsreaderDisplay-Regular"
    assert "DailyNews" in _text(pdf).replace(" ", "")


# ---------------------------------------------------------------------------
# Anthropic Serif, from wherever this computer has it
# ---------------------------------------------------------------------------

def _cff_font(family: str = "Test Serif") -> bytes:
    """A tiny OpenType font with CFF (cubic) outlines, like the shipped .otf files."""
    pytest.importorskip("fontTools")
    from fontTools.fontBuilder import FontBuilder
    from fontTools.pens.t2CharStringPen import T2CharStringPen

    fb = FontBuilder(1000, isTTF=False)
    fb.setupGlyphOrder([".notdef", "A"])
    fb.setupCharacterMap({ord("A"): "A"})
    charstrings = {}
    for name in (".notdef", "A"):
        pen = T2CharStringPen(600, None)
        pen.moveTo((50, 0))
        pen.curveTo((50, 400), (550, 400), (550, 0))
        pen.lineTo((300, -100))
        pen.closePath()
        charstrings[name] = pen.getCharString()
    fb.setupCFF(family.replace(" ", ""), {"FullName": family}, charstrings, {})
    fb.setupHorizontalMetrics({".notdef": (600, 50), "A": (600, 50)})
    fb.setupHorizontalHeader(ascent=800, descent=-200)
    fb.setupNameTable({"familyName": family, "styleName": "Regular"})
    fb.setupOS2(sTypoAscender=800, usWinAscent=800, usWinDescent=200)
    fb.setupPost()
    buf = io.BytesIO()
    fb.save(buf)
    return buf.getvalue()


def test_brand_font_names_are_recognised():
    key_for = brand_fonts.key_for
    assert key_for("AnthropicSerif-Display-Regular-Static.otf") == ("display", "regular")
    assert key_for("fonts/Anthropic Serif Text Medium.otf") == ("text", "medium")
    assert key_for("AnthropicSerif-Text-Regular.ttf") == ("text", "regular")
    assert key_for("AnthropicSerif-Text-RegularItalic.otf") is None
    assert key_for("AnthropicSerif-Display-Bold.otf") is None
    assert key_for("Newsreader-Regular.ttf") is None


def test_cff_fonts_are_converted_to_truetype_reportlab_can_embed(tmp_path):
    from fontTools.ttLib import TTFont as FTFont
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    converted = brand_fonts.to_truetype(_cff_font())
    font = FTFont(io.BytesIO(converted))
    assert "glyf" in font and "CFF " not in font
    path = tmp_path / "converted.ttf"
    path.write_bytes(converted)
    pdfmetrics.registerFont(TTFont("TestSerifConverted", str(path)))
    c = Canvas(str(tmp_path / "t.pdf"))
    c.setFont("TestSerifConverted", 20)
    c.drawString(72, 720, "A")
    c.save()
    assert PdfReader(str(tmp_path / "t.pdf")).pages[0].extract_text().strip() == "A"


@pytest.fixture
def own_pc(tmp_path, monkeypatch, font_search):
    """An installed app in tmp_path/app, nothing else on the computer."""
    (tmp_path / "app").mkdir()
    monkeypatch.setattr(brand_fonts, "_candidates", font_search)
    monkeypatch.setattr(brand_fonts, "is_frozen", lambda: True)
    monkeypatch.setattr(brand_fonts, "app_dir", lambda: tmp_path / "app")
    monkeypatch.setattr(brand_fonts, "data_path", lambda *parts: tmp_path.joinpath("app", *parts))
    monkeypatch.setattr(brand_fonts, "bundled", lambda: tmp_path / "bundle")
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    return tmp_path


def _font_zip(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as z:
        for name in ("AnthropicSerif-Display-Regular-Static.otf", "AnthropicSerif-Text-Regular-Static.otf",
                     "AnthropicSerif-Text-Medium-Static.otf", "AnthropicSerif-Text-RegularItalic-Static.otf"):
            z.writestr(f"Anthropic Serif/{name}", _cff_font())


def test_the_fonts_come_from_a_zip_in_downloads_and_stay_beside_the_app(own_pc):
    _font_zip(own_pc / "home" / "Downloads" / "Anthropic-Serif-fonts.zip")
    said = []
    folder = brand_fonts.keep(said.append)
    assert folder == own_pc / "app" / "fonts" and "3개" in said[-1]
    assert sorted(p.name for p in folder.iterdir()) == sorted(brand_fonts.WANTED.values())
    (own_pc / "home" / "Downloads" / "Anthropic-Serif-fonts.zip").unlink()
    assert brand_fonts.keep(said.append) == folder and len(said) == 1


def test_an_update_without_the_fonts_does_not_take_them_away(own_pc):
    (own_pc / "bundle").mkdir()
    for name in brand_fonts.WANTED.values():
        (own_pc / "bundle" / name).write_bytes(b"font")
    folder = brand_fonts.keep()
    for name in brand_fonts.WANTED.values():
        (own_pc / "bundle" / name).unlink()             # the next version comes without
    assert brand_fonts.keep() == folder and (folder / "AnthropicSerif-Text-Medium.ttf").read_bytes() == b"font"


def test_without_the_fonts_nothing_is_made_up(own_pc):
    folder = brand_fonts.keep()
    assert not folder.exists()


def test_a_broken_zip_is_passed_over(own_pc):
    (own_pc / "app" / "fonts_local").mkdir()
    (own_pc / "app" / "fonts_local" / "fonts.zip").write_bytes(b"not a zip")
    _font_zip(own_pc / "app" / "anthropic-serif.zip")
    said = []
    assert brand_fonts._complete(brand_fonts.keep(said.append))
    assert "fonts.zip" in said[0]


def test_brand_fonts_are_never_committed():
    ignore = (ROOT / ".gitignore").read_text(encoding="utf-8").split()
    assert {"fonts_local/", "/fonts/", "app/static/fonts/brand/"} <= set(ignore)
