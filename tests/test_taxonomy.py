"""UAMCO's table of contents: defined once, everything else derived from it."""
import re

from app.services import learned, llm_classifier as lc, taxonomy
from app.services.prompts import CLASSIFICATION_TAXONOMY, CLASSIFY_RULES


def test_six_categories_with_unique_codes():
    assert [c.name for c in taxonomy.TAXONOMY] == [
        "유암코와 매각 추진 피투자회사", "피투자회사 동향", "부실기업과 구조조정",
        "구조조정 법령과 판례", "M&A와 자본시장", "협업 운용사와 NPL 경쟁사"]
    assert len(taxonomy.CODES) == len(set(taxonomy.CODES))
    assert all(re.fullmatch(r"[a-z_]+", c) for c in taxonomy.CODES)
    assert taxonomy.FALLBACK_CODE in taxonomy.CODES


def test_every_subcategory_either_takes_articles_or_is_split_into_items():
    for cat in taxonomy.TAXONOMY:
        for sub in cat.subs:
            assert (sub.code is None) == bool(sub.items), sub.name
            assert sub.desc or sub.items, sub.name
            for item in sub.items:
                assert item.desc, item.name


def test_industry_headings_live_under_portfolio_news():
    industries = [i for cat in taxonomy.TAXONOMY for sub in cat.subs for i in sub.items]
    assert all(i.code.startswith("ind_") for i in industries)
    assert industries[-1].code == "ind_etc"        # the catch-all comes last
    assert taxonomy.path_of("ind_semi") == "피투자회사 동향 > 피투자회사 업종 동향 > 반도체"


def test_the_model_can_only_answer_with_known_codes():
    enum = lc._CLASSIFY_SCHEMA["properties"]["items"]["items"]["properties"]["c"]["enum"]
    assert enum == list(taxonomy.CODES)


def test_the_prompt_lists_every_code_and_people_see_no_codes():
    for code in taxonomy.CODES:
        assert f"[{code}]" in CLASSIFY_RULES
        assert code not in CLASSIFICATION_TAXONOMY
    assert "1. 유암코와 매각 추진 피투자회사" in CLASSIFICATION_TAXONOMY


def test_slots_cover_the_empty_tree_exactly():
    tree = taxonomy.empty_tree()
    slot = taxonomy.slots(tree)
    assert list(slot) == list(taxonomy.CODES)
    # Each slot is the tree's own list: filling it fills the tree.
    slot["ind_semi"].append("a1")
    slot["uamco"].append("a2")
    assert tree[1].subcategories[2].sub_items[2].articles == ["a1"]
    assert tree[0].subcategories[0].articles == ["a2"]


def test_review_page_paths_map_back_to_codes():
    paths = taxonomy.placement_to_code()
    for code in taxonomy.CODES:
        assert paths[taxonomy.path_of(code)] == code
    # An article dropped on a split subcategory itself counts as its 기타 item.
    assert paths["피투자회사 동향 > 피투자회사 업종 동향"] == "ind_etc"
    assert learned.PLACEMENT_TO_CODE == paths


def test_reading_order_follows_the_contents():
    assert taxonomy.rank("uamco") == 0
    assert taxonomy.rank("buyout") < taxonomy.rank("distress") < taxonomy.rank("partners")
    assert taxonomy.rank("unknown") == len(taxonomy.CODES)
