"""What a run covers: the thebell sections it reads and the industries that get
a heading — two sets of checkboxes on the settings page, saved in .env."""
import pytest
from fastapi.testclient import TestClient

from app import main
from app.config import Settings, settings
from app.routers import setup as setup_router
from app.services import sections, taxonomy, watchlist

INDUSTRY_AREAS = ["0401", "0402", "0403", "0404", "0405", "0406", "0407", "0408"]


@pytest.fixture
def env(monkeypatch, tmp_path):
    """A throwaway .env, and settings restored afterwards (reloads rewrite them)."""
    saved = {name: getattr(settings, name) for name in Settings.model_fields}
    path = tmp_path / ".env"
    monkeypatch.setattr(setup_router, "env_file", lambda: path)
    yield path
    for name, value in saved.items():
        object.__setattr__(settings, name, value)


# --- the section catalog -------------------------------------------------------

def test_catalog_is_thebells_menu():
    assert [g.name for g in sections.CATALOG] == ["Deal", "Finance", "Invest", "Industry"]
    assert len(sections.AREA_CODES) == len(set(sections.AREA_CODES)) == 23
    for g in sections.CATALOG:
        assert g.code.endswith("00") and all(a.code[:2] == g.code[:2] for a in g.areas)
    assert sections.DEFAULT_CODES == frozenset(sections.AREA_CODES) - {"0409"}


def test_default_plan_reads_three_groups_whole_and_industry_by_area():
    assert settings.CRAWL_SECTIONS == ""
    plan = sections.plan()
    assert plan[:3] == [("Deal", "0100"), ("Finance", "0200"), ("Invest", "0300")]
    assert [c for _, c in plan[3:]] == INDUSTRY_AREAS
    assert plan[3] == ("Industry - 테크", "0401")


def test_a_group_with_every_area_is_one_list_and_a_partial_one_is_read_by_area(monkeypatch):
    chosen = (set(sections.DEFAULT_CODES) - {"0203"}) | {"0409"}
    monkeypatch.setattr(settings, "CRAWL_SECTIONS", sections.selection_value(chosen))
    plan = sections.plan()
    labels = [label for label, _ in plan]
    assert [l for l in labels if l.startswith("Finance")] == [
        "Finance - 은행", "Finance - 증권", "Finance - 2금융", "Finance - 크레딧"]
    assert ("Industry", "0400") in plan and ("Deal", "0100") in plan
    assert len(plan) == 1 + 4 + 1 + 1


def test_selection_is_stored_compactly_and_read_back_defensively():
    assert sections.selection_value(sections.DEFAULT_CODES) == ""
    assert sections.selection_value(["0401", "0103"]) == "0103,0401"
    assert sections.parse_selection("") == sections.DEFAULT_CODES
    assert sections.parse_selection("9999, junk") == sections.DEFAULT_CODES
    assert sections.parse_selection(" 0103 ,0401") == {"0103", "0401"}


def test_overview_says_how_each_group_is_read(monkeypatch):
    monkeypatch.setattr(settings, "CRAWL_SECTIONS", "0103,0401,0402")
    ov = {g["name"]: g for g in sections.overview()}
    assert (ov["Deal"]["lists"], ov["Deal"]["whole"]) == (1, False)
    assert ov["Finance"]["lists"] == 0 and ov["Invest"]["lists"] == 0
    assert ov["Industry"]["lists"] == 2
    assert ov["Industry"]["excluded"][:2] == ["에너지", "운송"]
    assert [a["selected"] for a in ov["Deal"]["areas"]] == [False, False, True, False, False]


def test_the_crawl_reads_the_plan_it_is_given(monkeypatch):
    """No browser: the section loop is driven with navigation stubbed out."""
    from app.services import crawler

    visited = []
    monkeypatch.setattr(crawler, "_navigate_to_section", lambda driver, code: visited.append(code) or False)
    ctx = type("Ctx", (), {"driver": object()})()
    report: dict = {}
    import asyncio
    from datetime import datetime
    asyncio.run(crawler.crawl_all_categories(ctx, datetime(2026, 12, 17), datetime(2026, 12, 18),
                                             None, report, plan=[("Deal - M&A", "0103")]))
    assert visited == ["0103"]
    assert report["failed"] == ["Deal - M&A"]

    visited.clear()
    monkeypatch.setattr(settings, "CRAWL_SECTIONS", "0201,0202")
    asyncio.run(crawler.crawl_all_categories(ctx, datetime(2026, 12, 17), datetime(2026, 12, 18)))
    assert visited == ["0201", "0202"]


# --- the settings page -----------------------------------------------------------

def test_coverage_api_saves_both_selections_to_env(env):
    client = TestClient(main.app)
    first = client.get("/api/setup/coverage").json()
    assert first["industries"] == [i.code for i in taxonomy.DEFAULT_INDUSTRIES]
    assert set(first["sections"]) == sections.DEFAULT_CODES

    r = client.post("/api/setup/coverage", json={
        "industries": ["ind_food", "ind_semi"], "sections": ["0103", "0401", "0402"]})
    assert r.status_code == 200
    body = r.json()
    assert body["industries"] == ["ind_semi", "ind_food"]
    assert body["plan"] == ["Deal - M&A", "Industry - 테크", "Industry - 제조"]
    text = env.read_text(encoding="utf-8")
    assert "TOC_INDUSTRIES=ind_semi,ind_food" in text and "CRAWL_SECTIONS=0103,0401,0402" in text
    assert settings.TOC_INDUSTRIES == "ind_semi,ind_food"
    assert "[ind_food]" in taxonomy.outline()

    # Only what is on the form changes.
    client.post("/api/setup/coverage", json={"industries": []})
    assert settings.TOC_INDUSTRIES == "none" and settings.CRAWL_SECTIONS == "0103,0401,0402"

    # Back to the defaults: the keys are emptied, so later default changes apply.
    r = client.post("/api/setup/coverage", json={
        "industries": [i.code for i in taxonomy.DEFAULT_INDUSTRIES],
        "sections": sorted(sections.DEFAULT_CODES)})
    assert r.json()["industries"] == [i.code for i in taxonomy.DEFAULT_INDUSTRIES]
    text = env.read_text(encoding="utf-8")
    assert "TOC_INDUSTRIES=\n" in text and "CRAWL_SECTIONS=\n" in text


@pytest.mark.parametrize("body,message", [
    ({"sections": []}, "하나 이상"),
    ({"sections": ["0103", "9999"]}, "모르는 더벨 섹션"),
    ({"industries": ["ind_semi", "ind_nope"]}, "모르는 업종"),
])
def test_coverage_api_refuses_bad_selections(env, body, message):
    r = TestClient(main.app).post("/api/setup/coverage", json=body)
    assert r.status_code == 400 and message in r.json()["message"]
    assert not env.exists()


def test_settings_page_shows_checkboxes_with_defaults_marked(env, monkeypatch):
    monkeypatch.setattr(settings, "ANTHROPIC_API_KEY", "test")
    monkeypatch.setattr(settings, "ONBOARDED", True)
    monkeypatch.setattr(settings, "TOC_INDUSTRIES", "ind_semi,ind_bio")
    html = TestClient(main.app).get("/setup").text
    assert html.count('name="industry" value="') == len(taxonomy.INDUSTRIES)
    assert html.count('name="section" value="') == len(sections.AREA_CODES)
    # 반도체 and 바이오 are ticked; 제지 is a default but not chosen now.
    for code, ticked in (("ind_semi", True), ("ind_bio", True), ("ind_paper", False)):
        tag = html.split(f'value="{code}"', 1)[1].split(">", 1)[0]
        assert ("checked" in tag) == ticked, code
    assert html.count('data-default="1"') == len(taxonomy.DEFAULT_INDUSTRIES) + len(sections.DEFAULT_CODES)
    # The settings sheet shows every section but the wizard's last page.
    assert 'data-step="7" data-final' in html


# --- what the choice changes elsewhere --------------------------------------------

def test_home_page_shows_how_each_section_is_read(monkeypatch):
    monkeypatch.setattr(settings, "ANTHROPIC_API_KEY", "test")
    monkeypatch.setattr(settings, "ONBOARDED", True)
    client = TestClient(main.app)
    html = client.get("/").text
    assert "8개 분야 · 문화콘텐츠 제외" in html
    assert '"Industry": {' in html or '"Industry":{' in html     # the plan, for the progress script

    monkeypatch.setattr(settings, "CRAWL_SECTIONS", "0103,0401")
    html = client.get("/").text
    stage = html.split('id="stage-finance"', 1)[0].rsplit("<div", 1)[1]
    assert "skipped" in stage
    assert "설정에서 뺐어요" in html


def test_watchlist_hints_follow_the_contents(monkeypatch):
    data = {"format": watchlist.FORMAT, "self": [], "companies": [], "partners": [], "npl_peers": [],
            "hints": {"ind_semi": [{"terms": ["웨이퍼"], "must": [], "exclude": []}],
                      "ind_consumer": [{"terms": ["K뷰티"], "must": [], "exclude": []}],
                      "cr_funds": [{"terms": ["구조혁신펀드"], "must": [], "exclude": []}]}}
    monkeypatch.setattr(watchlist, "load", lambda: data)
    block = watchlist.prompt_block()
    assert "- ind_semi: 웨이퍼" in block
    assert "- ind_cosmetics: K뷰티" in block          # saved by the previous version
    monkeypatch.setattr(settings, "TOC_INDUSTRIES", "ind_bio")
    block = watchlist.prompt_block()
    assert "ind_semi" not in block and "ind_cosmetics" not in block
    assert "- cr_funds: 구조혁신펀드" in block
