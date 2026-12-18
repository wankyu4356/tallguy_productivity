"""UAMCO's table of contents: defined once, everything else derived from it.

The industry headings are a fixed catalog; which of them appear is a setting
(TOC_INDUSTRIES). conftest.py resets it to the defaults for every test.
"""
import re

import pytest

from app.config import settings
from app.services import learned, llm_classifier as lc, taxonomy
from app.services.prompts import classification_taxonomy, classify_rules, recommend_system_prompt

FIXED = ["인수/투자유치", "투자회수", "기타 IB 동향", "채권", "PF/건설부동산", "은행"]
FIXED_CODES = ["deal", "exit", "ib_etc", "bond", "pf_re", "bank"]
HEADINGS = [*FIXED, "포트폴리오 산업별 동향"]


def _industry_codes(toc):
    return [c for c in toc.codes if c.startswith("ind_")]


def _enum(toc):
    return lc._classify_schema(toc)["properties"]["items"]["items"]["properties"]["c"]["enum"]


def test_seven_headings_with_unique_codes():
    toc = taxonomy.current()
    assert [c.name for c in toc.categories] == HEADINGS
    assert list(toc.codes[:6]) == FIXED_CODES
    assert len(toc.codes) == len(set(toc.codes))
    assert all(re.fullmatch(r"[a-z_]+", c) for c in toc.codes)
    assert taxonomy.FALLBACK_CODE in toc.codes


@pytest.mark.parametrize("industries", [
    taxonomy.DEFAULT_INDUSTRIES, (), taxonomy.INDUSTRIES], ids=["defaults", "none", "all"])
def test_every_heading_either_takes_articles_or_is_split(industries):
    toc = taxonomy.build(industries)
    assert [c.name for c in toc.categories] == HEADINGS
    assert len(toc.codes) == len(set(toc.codes))
    for cat in toc.categories:
        assert (cat.code is None) == bool(cat.subs), cat.name
        assert cat.desc or cat.subs, cat.name
        for sub in cat.subs:
            assert sub.code and sub.desc, sub.name
    last = toc.categories[-1]
    if industries:      # the chosen industries, then 기타 업종
        assert [s.code for s in last.subs] == [i.code for i in industries] + ["ind_etc"]
    else:               # nothing chosen: the heading takes the articles itself
        assert last.code == "ind_etc" and not last.subs


def test_every_industry_gets_a_letter():
    lines = [ln for ln in taxonomy.build(taxonomy.INDUSTRIES).headings().splitlines()
             if ln.startswith("   ")]
    assert len(lines) == len(taxonomy.INDUSTRIES) + 1
    assert lines[0] == "   A. 반도체" and lines[-1] == "   W. 기타 업종"


def test_industry_catalog_is_well_formed():
    codes = [i.code for i in taxonomy.INDUSTRIES]
    assert len(codes) == len(set(codes))
    assert all(re.fullmatch(r"ind_[a-z]+", c) for c in codes)
    assert taxonomy.ETC_CODE not in codes
    assert [i.group for i in taxonomy.INDUSTRIES] == sorted(
        (i.group for i in taxonomy.INDUSTRIES), key=taxonomy.INDUSTRY_GROUPS.index)
    assert all(w == w.lower() and " " not in w for i in taxonomy.INDUSTRIES for w in i.words)
    assert all(i.words for i in taxonomy.INDUSTRIES)
    # The defaults: the team's own industry topics plus the bigger portfolio industries.
    assert [i.name for i in taxonomy.DEFAULT_INDUSTRIES] == [
        "반도체", "디스플레이 부품", "2차전지·ESS", "제지·포장재", "자동차 부품", "기계·금속 가공",
        "조선기자재", "항공 부품", "태양광·신재생", "환경·폐기물", "건설·건자재", "화장품"]
    assert all(v in codes for v in taxonomy.LEGACY_CODES.values())


def test_defaults_until_the_settings_page_says_otherwise():
    assert settings.TOC_INDUSTRIES == ""
    toc = taxonomy.current()
    assert toc.industries == taxonomy.DEFAULT_INDUSTRIES
    assert _industry_codes(toc)[-1] == "ind_etc"        # the catch-all comes last
    assert taxonomy.path_of("ind_semi") == "포트폴리오 산업별 동향 > 반도체"
    assert taxonomy.path_of("deal") == "인수/투자유치"


def test_selection_round_trips_through_the_setting(monkeypatch):
    assert taxonomy.selection_value([i.code for i in taxonomy.DEFAULT_INDUSTRIES]) == ""
    assert taxonomy.selection_value([]) == "none"
    value = taxonomy.selection_value(["ind_food", "ind_semi", "ind_bogus"])
    assert value == "ind_semi,ind_food"                  # catalog order, unknown dropped

    monkeypatch.setattr(settings, "TOC_INDUSTRIES", value)
    toc = taxonomy.current()
    assert _industry_codes(toc) == ["ind_semi", "ind_food", "ind_etc"]
    assert "ind_paper" not in toc.codes

    monkeypatch.setattr(settings, "TOC_INDUSTRIES", "none")
    toc = taxonomy.current()
    assert _industry_codes(toc) == ["ind_etc"]
    cat = toc.categories[-1]                             # takes articles itself now
    assert cat.code == "ind_etc" and not cat.subs
    assert toc.placement_to_code()["포트폴리오 산업별 동향"] == "ind_etc"

    # Codes from another version are ignored; nothing left means the defaults.
    monkeypatch.setattr(settings, "TOC_INDUSTRIES", "ind_retired_code")
    assert taxonomy.current().industries == taxonomy.DEFAULT_INDUSTRIES


def test_the_model_can_only_answer_with_known_codes(monkeypatch):
    assert _enum(taxonomy.current()) == list(taxonomy.codes())
    monkeypatch.setattr(settings, "TOC_INDUSTRIES", "ind_bio")
    enum = _enum(taxonomy.current())
    assert enum == [*FIXED_CODES, "ind_bio", "ind_etc"]


def test_the_prompt_lists_every_code_and_people_see_no_codes():
    rules = classify_rules()
    people = classification_taxonomy()
    for code in taxonomy.codes():
        assert f"[{code}]" in rules
        assert code not in people
    assert people.splitlines()[:8] == [
        "1. 인수/투자유치", "2. 투자회수", "3. 기타 IB 동향", "4. 채권", "5. PF/건설부동산", "6. 은행",
        "7. 포트폴리오 산업별 동향", "   A. 반도체"]
    # Each fixed heading has a rule that leads to it.
    order = rules.split("## 판단 순서")[1].split("## 자주 틀리는 경우")[0]
    for code in FIXED_CODES:
        assert f"→ {code}" in order, code


def test_prompts_follow_the_industry_selection(monkeypatch):
    base_notes = classify_rules().split("## 자주 틀리는 경우")[1]
    assert "ind_construction" in base_notes            # builders vs building materials

    monkeypatch.setattr(settings, "TOC_INDUSTRIES", "ind_food,ind_steel")
    rules = classify_rules()
    assert "[ind_food]" in rules and "[ind_steel]" in rules and "[ind_semi]" not in rules
    assert "ind_construction" not in rules
    assert "업황을 챙기는 업종(철강·비철금속, 식품)" in recommend_system_prompt()

    monkeypatch.setattr(settings, "TOC_INDUSTRIES", "none")
    rules = classify_rules()
    assert "ind_로 시작하는 코드" not in rules and "그 회사들 업종의 업황·가격·수요 → ind_etc" in rules
    assert "업황을 챙기는 업종" not in recommend_system_prompt()
    assert "그 회사들의 업종 업황" in recommend_system_prompt()


def test_slots_cover_the_empty_tree_exactly():
    tree = taxonomy.empty_tree()
    slot = taxonomy.slots(tree)
    assert list(slot) == list(taxonomy.codes())
    # Each slot is the tree's own list: filling it fills the tree.
    slot["ind_semi"].append("a1")
    slot["deal"].append("a2")
    assert tree[6].subcategories[0].articles == ["a1"]
    assert tree[0].articles == ["a2"] and not tree[0].subcategories
    assert taxonomy.current().order(slot) == ["a2", "a1"]


def test_slots_of_a_tree_made_under_another_selection():
    old = taxonomy.build((taxonomy.INDUSTRIES[0],)).empty_tree()      # 반도체 only
    slot = taxonomy.build(taxonomy.DEFAULT_INDUSTRIES[1:3]).slots(old)
    assert "ind_semi" not in slot and "ind_display" not in slot      # not shared
    assert "ind_etc" in slot and "ib_etc" in slot                    # shared headings map
    slot["ib_etc"].append("x")
    assert old[2].articles == ["x"]


def test_review_page_paths_map_back_to_codes(monkeypatch):
    paths = taxonomy.placement_to_code()
    for code in taxonomy.codes():
        assert paths[taxonomy.path_of(code)] == code
    assert paths["인수/투자유치"] == "deal"
    # An article dropped on the industry heading itself counts as 기타 업종.
    assert paths["포트폴리오 산업별 동향"] == "ind_etc"
    assert learned.placement_to_code() == paths
    # A heading switched off maps to nothing, so edits made under it are skipped.
    monkeypatch.setattr(settings, "TOC_INDUSTRIES", "ind_food")
    assert "포트폴리오 산업별 동향 > 반도체" not in learned.placement_to_code()


def test_reading_order_follows_the_contents():
    assert [taxonomy.rank(c) for c in FIXED_CODES] == list(range(6))
    assert taxonomy.rank("bank") < taxonomy.rank("ind_semi") < taxonomy.rank("ind_etc")
    assert taxonomy.rank("unknown") == len(taxonomy.codes())


@pytest.mark.parametrize("title,code", [
    ("반도체", "ind_semi"), ("2차전지와 태양광", "ind_battery"), ("조선기자재", "ind_shipequip"),
    ("조선", "ind_shipbuilding"), ("건설기계 부품", "ind_machinery"), ("항공 부품", "ind_aero"),
    ("ESS", "ind_battery"), ("화장품", "ind_cosmetics"), ("신소재", "ind_etc"), ("", "ind_etc"),
])
def test_workbook_industry_topics_map_to_the_catalog(title, code):
    assert taxonomy.industry_for_topic(title) == code


def test_catalog_for_the_settings_page_marks_defaults_and_choices(monkeypatch):
    monkeypatch.setattr(settings, "TOC_INDUSTRIES", "ind_semi,ind_bio")
    groups = taxonomy.catalog()
    assert [g["group"] for g in groups] == list(taxonomy.INDUSTRY_GROUPS)
    items = {i["code"]: i for g in groups for i in g["items"]}
    assert len(items) == len(taxonomy.INDUSTRIES)
    assert items["ind_semi"]["selected"] and items["ind_semi"]["default"]
    assert items["ind_bio"]["selected"] and not items["ind_bio"]["default"]
    assert not items["ind_paper"]["selected"] and items["ind_paper"]["default"]
