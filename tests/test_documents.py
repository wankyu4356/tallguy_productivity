"""Word and PDF tables of contents follow the UAMCO headings: every category
prints, empty subcategories and items don't, letters stay contiguous."""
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


_PLACED = {"a1": "sale_market", "a2": "ind_semi", "a3": "ind_env", "a4": "exit"}

_EXPECTED = [
    "1. 유암코와 매각 추진 피투자회사",
    "A. 원매자 동향과 매각 대상 업황",       # 유암코 and 매각 추진 are empty: B becomes A
    "(1)  기사 a1",
    "2. 피투자회사 동향",
    "A. 피투자회사 업종 동향",
    "- 반도체",
    "(1)  기사 a2",
    "- 환경·폐기물",
    "(1)  기사 a3",
    "3. 부실기업과 구조조정",
    "해당 기사 없음",
    "4. 구조조정 법령과 판례",
    "해당 기사 없음",
    "5. M&A와 자본시장",
    "A. 투자금 회수",
    "(1)  기사 a4",
    "6. 협업 운용사와 NPL 경쟁사",
    "해당 기사 없음",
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
    assert flat.count("해당기사없음") == 3
    # Empty headings are left out: no second letter, no 유암코 or Buy-out line.
    assert "B." not in flat and "A.유암코\n" not in flat and "Buy-out" not in flat
    assert [entry["article_id"] for entry in links] == list(_PLACED)


def test_an_article_left_out_of_the_pdf_does_not_keep_its_heading():
    result, arts = _filed(_PLACED)
    in_pdf = [a for a in arts if a.info.id != "a3"]       # its page failed to print
    pdf, _ = _build_index_pdf(in_pdf, {"a1": 2, "a2": 3, "a4": 4}, result)
    flat = "".join(p.extract_text() for p in PdfReader(io.BytesIO(pdf)).pages).replace(" ", "")
    assert "-반도체" in flat and "환경·폐기물" not in flat
