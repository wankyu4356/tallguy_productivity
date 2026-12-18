"""Word and PDF tables of contents follow the UAMCO headings: every category
prints, empty subcategories don't, letters stay contiguous."""
import io

from docx import Document
from pypdf import PdfReader

from app.models.schemas import ArticleInfo, ArticleWithContent, ClassifiedOutput
from app.services import taxonomy
from app.services.docx_generator import generate_docx
from app.services.pdf_merger import _build_index_pdf


def _filed(placements: dict[str, str]) -> tuple[ClassifiedOutput, list[ArticleWithContent]]:
    tree = taxonomy.empty_tree()
    slot = taxonomy.slots(tree)
    for aid, code in placements.items():
        slot[code].append(aid)
    arts = [ArticleWithContent(info=ArticleInfo(id=aid, title=f"기사 {aid}", url=f"https://x/{aid}",
                                                category="Deal"))
            for aid in placements]
    return ClassifiedOutput(categories=tree, article_order=list(placements)), arts


_PLACED = {"a1": "deal", "a2": "bank", "a3": "ind_semi", "a4": "ind_env"}     # reading order

_EXPECTED = [
    "1. 인수/투자유치",
    "(1)  기사 a1",
    "2. 투자회수",
    "해당 기사 없음",
    "3. 기타 IB 동향",
    "해당 기사 없음",
    "4. 채권",
    "해당 기사 없음",
    "5. PF/건설부동산",
    "해당 기사 없음",
    "6. 은행",
    "(1)  기사 a2",
    "7. 포트폴리오 산업별 동향",
    "A. 반도체",
    "(1)  기사 a3",
    "B. 환경·폐기물",                  # 디스플레이 … 태양광 are empty: the letters close up
    "(1)  기사 a4",
]


def test_word_contents_print_only_what_holds_articles(tmp_path):
    result, arts = _filed(_PLACED)
    path = generate_docx(result, arts, tmp_path / "목차.docx", "2026-12-18")
    lines = [p.text for p in Document(str(path)).paragraphs if p.text.strip()]
    assert lines[0] == "(더벨) Daily News Clipping 2026-12-18"
    assert lines[1:] == _EXPECTED


def test_pdf_contents_match_the_word_layout():
    result, arts = _filed(_PLACED)
    pdf, links = _build_index_pdf(arts, {aid: n for n, aid in enumerate(_PLACED, start=2)}, result)
    text = "\n".join(page.extract_text() for page in PdfReader(io.BytesIO(pdf)).pages)
    flat = text.replace(" ", "")
    # Headings in the same order as the Word file (articles show as dot-leader lines).
    pos = -1
    for heading in [h for h in _EXPECTED if not h.startswith("(")]:
        found = flat.find(heading.replace(" ", ""), pos + 1)
        assert found > pos, heading
        pos = found
    assert flat.count("해당기사없음") == 4
    # Empty subheadings are left out: no third letter, no 디스플레이 line.
    assert "C." not in flat and "디스플레이" not in flat
    assert [entry["article_id"] for entry in links] == list(_PLACED)


def test_an_article_left_out_of_the_pdf_does_not_keep_its_heading():
    result, arts = _filed(_PLACED)
    in_pdf = [a for a in arts if a.info.id != "a4"]       # its page failed to print
    pdf, _ = _build_index_pdf(in_pdf, {"a1": 2, "a2": 3, "a3": 4}, result)
    flat = "".join(p.extract_text() for p in PdfReader(io.BytesIO(pdf)).pages).replace(" ", "")
    assert "A.반도체" in flat and "환경·폐기물" not in flat
