"""Every page renders for the session states it serves, with what the user needs on it."""
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app import main
from app.models.schemas import (ArticleInfo, ArticleRecommendation, ArticleWithContent,
                                ClassificationCategory, ClassificationSubcategory,
                                ClassificationSubItem, ClassifiedOutput, ProgressState,
                                SessionState, SessionStatus)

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
