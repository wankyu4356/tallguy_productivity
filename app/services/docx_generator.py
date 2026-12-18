from pathlib import Path

from docx import Document
from docx.shared import Pt, Inches, Cm, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

from app.models.schemas import ClassifiedOutput, ArticleWithContent
from app.services.report_cover import INK_3_HEX, PAPER_HEX
from app.utils.logging import get_logger
from app.utils.paths import resource_path

logger = get_logger(__name__)

# Settings elements that come before w:displayBackgroundShape, nearest first.
_BEFORE_BACKGROUND_SHAPE = ("w:doNotDisplayPageBoundaries", "w:removeDateAndTime",
                            "w:removePersonalInformation", "w:zoom", "w:view",
                            "w:writeProtection")


def _parchment(doc) -> None:
    """Give the pages the report's ivory paper colour.

    Word shows it on screen; when printing it leaves it out unless "Print
    background colors and images" is switched on, so printouts stay white.
    """
    root = doc.element
    if root.find(qn("w:background")) is None:
        background = OxmlElement("w:background")
        background.set(qn("w:color"), PAPER_HEX.lstrip("#"))
        root.insert(0, background)
    settings = doc.settings.element
    if settings.find(qn("w:displayBackgroundShape")) is None:
        shape = OxmlElement("w:displayBackgroundShape")
        anchor = next((el for el in (settings.find(qn(tag)) for tag in _BEFORE_BACKGROUND_SHAPE)
                       if el is not None), None)
        if anchor is not None:
            anchor.addnext(shape)
        else:
            settings.insert(0, shape)


def _letterhead(doc, date_str: str) -> None:
    """UAMCO CI on the left of the page header, the title and date on the right."""
    section = doc.sections[0]
    p = section.header.paragraphs[0]
    ci = resource_path("app", "static", "img", "uamco-ci.png")
    if ci.exists():
        p.add_run().add_picture(str(ci), height=Cm(0.85))
    width = section.page_width - section.left_margin - section.right_margin
    p.paragraph_format.tab_stops.add_tab_stop(width, WD_TAB_ALIGNMENT.RIGHT)
    run = p.add_run(f"\tDaily News Clipping · {date_str}")
    run.font.size = Pt(8.5)
    run.font.color.rgb = RGBColor.from_string(INK_3_HEX.lstrip("#"))


def generate_docx(
    classification: ClassifiedOutput,
    articles: list[ArticleWithContent],
    output_path: Path,
    date_str: str,
    paper: bool = True,
) -> Path:
    """Generate the DOCX table of contents.

    The page header carries the UAMCO CI; with paper the pages are
    ivory on screen, like the merged PDF.

    Layout (the headings come from app/services/taxonomy.py):
    (더벨) Daily News Clipping <date>
    1. 유암코와 매각 추진 피투자회사
       A. 유암코
          (1) article title
       B. 원매자 동향과 매각 대상 업황
          (1) article title
    2. 피투자회사 동향
       A. 피투자회사 업종 동향
          - 반도체
            (1) article title
    3. 부실기업과 구조조정
       해당 기사 없음
    ...

    All six categories always print, so their numbers mean the same thing
    every day. Subcategories and items print only when they hold an article,
    lettered in order of what is printed.
    """
    articles_map = {a.info.id: a for a in articles}

    doc = Document()

    # Set default font
    style = doc.styles["Normal"]
    font = style.font
    font.name = "맑은 고딕"
    font.size = Pt(10)

    try:
        _letterhead(doc, date_str)
        if paper:
            _parchment(doc)
    except Exception as e:     # the contents matter more than the decoration
        logger.warning(f"DOCX 머리글·종이색을 넣지 못했습니다: {type(e).__name__}: {e}")

    # Title
    title = doc.add_paragraph()
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = title.add_run(f"(더벨) Daily News Clipping {date_str}")
    run.bold = True
    run.font.size = Pt(16)

    doc.add_paragraph()  # Blank line

    # Fixed indent levels (cm)
    _INDENT_CAT = Cm(0)       # 1. 유암코와 매각 추진 피투자회사
    _INDENT_SUB = Cm(0.8)     # A. 유암코
    _INDENT_ITEM = Cm(1.6)    # - 반도체
    _INDENT_ART_L1 = Cm(0.8)  # articles filed on a category itself
    _INDENT_ART_L2 = Cm(1.6)  # articles under subcategory
    _INDENT_ART_L3 = Cm(2.4)  # articles under sub-item

    def add_articles(article_ids: list[str], indent: Cm):
        if not article_ids:
            return
        count = 0
        for aid in article_ids:
            a = articles_map.get(aid)
            if a:
                count += 1
                title_text = a.info.title.strip()
                p = doc.add_paragraph()
                p.paragraph_format.left_indent = indent
                p.paragraph_format.first_line_indent = Cm(0)
                p.paragraph_format.space_after = Pt(2)
                p.paragraph_format.space_before = Pt(0)
                run = p.add_run(f"({count})  {title_text}")
                run.font.size = Pt(10)

    def has(ids: list[str]) -> bool:
        return any(aid in articles_map for aid in ids)

    def heading(text: str, indent, size: int, bold: bool, before: int, after: int = 2):
        p = doc.add_paragraph()
        p.paragraph_format.left_indent = indent
        p.paragraph_format.first_line_indent = Cm(0)
        p.paragraph_format.space_before = Pt(before)
        p.paragraph_format.space_after = Pt(after)
        run = p.add_run(text)
        run.bold = bold
        run.font.size = Pt(size)
        return run

    for cat_num, cat in enumerate(classification.categories, 1):
        heading(f"{cat_num}. {cat.name}", _INDENT_CAT, 12, True, 12)
        printed = False
        subs = [s for s in cat.subcategories
                if has(s.articles) or any(has(i.articles) for i in s.sub_items)]
        for sub_idx, sub in enumerate(subs):
            heading(f"{chr(65 + sub_idx)}. {sub.name}", _INDENT_SUB, 11, True, 6)
            for sub_item in sub.sub_items:
                if has(sub_item.articles):
                    heading(f"- {sub_item.name}", _INDENT_ITEM, 10, False, 4, 1)
                    add_articles(sub_item.articles, indent=_INDENT_ART_L3)
            if has(sub.articles):
                add_articles(sub.articles, indent=_INDENT_ART_L2)
            printed = True
        if has(cat.articles):
            add_articles(cat.articles, indent=_INDENT_ART_L1)
            printed = True
        if not printed:
            run = heading("해당 기사 없음", _INDENT_SUB, 10, False, 2)
            run.italic = True

    doc.save(str(output_path))
    logger.info(f"DOCX generated: {output_path}")
    return output_path
