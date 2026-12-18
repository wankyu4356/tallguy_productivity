"""Every page renders for the session states it serves, with what the user needs on it."""
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app import main
from app.config import settings
from app.models.schemas import (ArticleInfo, ArticleRecommendation, ArticleWithContent,
                                ClassificationCategory, ClassificationSubcategory,
                                ClassificationSubItem, ClassifiedOutput, ProgressState,
                                SessionState, SessionStatus)
from app.services import taxonomy, watchlist

NOW = datetime(2026, 12, 18, 9, 0)
ARTS = [ArticleInfo(id=f"a{i}", title=f"기사 제목 {i}", url=f"https://example.com/{i}",
                    category="Deal", subcategory="M&A", published_at=NOW - timedelta(hours=i),
                    summary=f"요약 {i}") for i in range(8)]
IDS = [a.id for a in ARTS]
TREE = ClassifiedOutput(categories=[
    ClassificationCategory(name="Deal", subcategories=[
        ClassificationSubcategory(name="M&A", sub_items=[
            ClassificationSubItem(name="국내", articles=IDS[0:2]),
            ClassificationSubItem(name="해외", articles=IDS[2:3])]),
        ClassificationSubcategory(name="IPO", articles=IDS[3:5])]),
    # Filed straight under the category, with no subcategory in between.
    ClassificationCategory(name="Fundraising", articles=IDS[5:7]),
    ClassificationCategory(name="기타", articles=IDS[7:8]),
], article_order=IDS)


@pytest.fixture
def session(monkeypatch):
    made = []

    def make(status, **kw):
        s = SessionState(session_id=f"t-{status.value}-{len(made)}", status=status, articles=ARTS,
                         date_from=NOW - timedelta(days=1), date_to=NOW, **kw)
        main.sessions[s.session_id] = s
        made.append(s.session_id)
        return s

    yield make
    for sid in made:
        main.sessions.pop(sid, None)


@pytest.fixture
def client():
    return TestClient(main.app)


def test_the_result_tree_lists_every_article_including_ones_filed_under_a_category(session, client):
    s = session(SessionStatus.DONE, selected_ids=IDS, classification=TREE,
                articles_with_content=[ArticleWithContent(info=a) for a in ARTS])
    html = client.get(f"/result/{s.session_id}").text
    for a in ARTS:
        assert a.title in html
    assert html.count('class="cat-3"') == len(ARTS)
    assert f"/api/download/{s.session_id}" in html



def test_the_result_tree_shows_what_the_documents_show(session, client):
    """Every category, but only the subheadings that hold an article, lettered in order."""
    tree = taxonomy.empty_tree()
    slot = taxonomy.slots(tree)
    slot["deal"].append("a0")
    slot["exit"].append("a1")
    slot["ind_env"].append("a2")
    s = session(SessionStatus.DONE, selected_ids=IDS[:3],
                classification=ClassifiedOutput(categories=tree, article_order=IDS[:3]),
                articles_with_content=[ArticleWithContent(info=a) for a in ARTS[:3]])
    html = client.get(f"/result/{s.session_id}").text
    assert html.count('class="cat-1"') == 7
    assert "1. 인수/투자유치" in html and "2. 투자회수" in html and "7. 포트폴리오 산업별 동향" in html
    assert "A. 환경·폐기물" in html and "반도체" not in html and "B. " not in html
    assert html.count("해당 기사 없음") == 4


def test_home_suggests_uploading_the_team_workbook_until_there_is_one(client, monkeypatch):
    monkeypatch.setattr(settings, "ANTHROPIC_API_KEY", "test")
    monkeypatch.setattr(settings, "ONBOARDED", True)
    assert 'href="/setup#wl-status"' in client.get("/").text
    monkeypatch.setattr(watchlist, "summary", lambda: {"loaded": True})
    assert 'href="/setup#wl-status"' not in client.get("/").text

def test_the_review_page_marks_recommendations_that_need_a_second_look(session, client):
    recs = [ArticleRecommendation(article_id="a0", recommended=True, reason="딜 규모가 큼"),
            ArticleRecommendation(article_id="a1", recommended=True, failed=True)]
    s = session(SessionStatus.RECOMMEND_DONE, recommendations=recs)
    html = client.get(f"/review/{s.session_id}").text
    assert "딜 규모가 큼" in html and "확인 필요" in html
    # The AI tab opens first once there are recommendations; the full list otherwise.
    assert 'id="tab-recommend"' in html and 'aria-selected="true"' in html
    bare = session(SessionStatus.CRAWL_DONE)
    assert client.get(f"/review/{bare.session_id}").status_code == 200


@pytest.mark.parametrize("status,path,expect", [
    (SessionStatus.REVIEW_READY, "/review-index/{}", "classification-tree"),
    (SessionStatus.GENERATING, "/progress/{}", "progress-steps"),
    (SessionStatus.ERROR, "/result/{}", "문제가 생겼어요"),
    (SessionStatus.GENERATING, "/result/{}", "아직 진행 중이에요"),
])
def test_each_page_renders_in_the_pixel_ui(session, client, status, path, expect):
    s = session(status, selected_ids=IDS, classification=TREE, error="로그인 실패",
                progress=ProgressState(phase="fetch", label="저장 중", current=1, total=8))
    r = client.get(path.format(s.session_id))
    assert r.status_code == 200
    assert expect in r.text
    assert "/static/js/clawd.js" in r.text and "/static/css/style.css" in r.text


def test_an_unknown_session_is_a_404(client):
    for path in ("/review/nope", "/review-index/nope", "/progress/nope", "/result/nope"):
        assert client.get(path).status_code == 404


def test_the_progress_log_is_not_printed_twice(session, client):
    """The page renders the log so far; the stream must send only what is
    newer (it used to replay all of it, so every line appeared twice)."""
    msgs = ["로그인 성공! (5초)", "Deal: 81개 수집 완료 (9초)", "크롤링 완료: 81개 기사"]
    s = session(SessionStatus.CRAWL_DONE, progress_messages=list(msgs))
    html = client.get(f"/progress/{s.session_id}").text
    assert all(m in html for m in msgs)
    assert f"?since=${{SHOWN}}" in html and "const SHOWN = 3;" in html

    body = client.get(f"/api/progress/{s.session_id}?since=3").text
    assert not any(f"data: {m}" in body for m in msgs)
    assert "event: done\ndata: crawl_done" in body

    body = client.get(f"/api/progress/{s.session_id}?since=2").text
    assert "data: 크롤링 완료: 81개 기사" in body and "data: Deal" not in body
    # Pages that draw nothing first still get everything.
    body = client.get(f"/api/progress/{s.session_id}").text
    assert all(f"data: {m}" in body for m in msgs)
    # A count from a stale page cannot skip past the end or go negative.
    assert "event: done" in client.get(f"/api/progress/{s.session_id}?since=99").text
    assert "data: 로그인 성공" in client.get(f"/api/progress/{s.session_id}?since=-5").text
