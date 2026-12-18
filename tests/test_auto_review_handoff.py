"""A run the unattended runner held shows up in the app, and confirming it
there builds the files in the archive and delivers them."""
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from reportlab.pdfgen import canvas

from app import main
from app.auto import notify, state
from app.config import settings
from app.models.schemas import (ArticleInfo, ArticleWithContent, ClassificationCategory,
                                ClassificationSubcategory, ClassifiedOutput, SessionState,
                                SessionStatus)
from app.routers import clipper

KST = ZoneInfo("Asia/Seoul")


@pytest.fixture
def held(monkeypatch, tmp_path):
    for name, sub in (("ARCHIVE_DIR", "archive"), ("STATE_DIR", "state")):
        monkeypatch.setattr(settings, name, tmp_path / sub)
    monkeypatch.setattr(settings, "DELIVERY_DIR", str(tmp_path / "share"))
    monkeypatch.setattr(settings, "ANTHROPIC_API_KEY", "test")
    monkeypatch.setattr(settings, "ONBOARDED", True)
    monkeypatch.setattr(notify, "send", lambda *a, **k: {"webhook": "ok"})
    main.sessions.clear()

    run_dir = tmp_path / "archive" / "2026-12-17"
    (run_dir / "individual").mkdir(parents=True)
    arts = []
    for i in range(3):
        info = ArticleInfo(id=f"a{i}", title=f"기사 {i}", url="u", category="Deal")
        pdf = run_dir / "individual" / f"a{i}.pdf"
        c = canvas.Canvas(str(pdf)); c.drawString(72, 720, info.title); c.save()
        arts.append(ArticleWithContent(info=info, content="본문 " * 100, pdf_path=str(pdf)))
    session = SessionState(
        session_id="held-1", status=SessionStatus.REVIEW_READY,
        articles=[a.info for a in arts], articles_with_content=arts,
        selected_ids=[a.info.id for a in arts],
        classification=ClassifiedOutput(
            categories=[ClassificationCategory(name="Deal", subcategories=[
                ClassificationSubcategory(name="투자회수", articles=[a.info.id for a in arts])])],
            article_order=[a.info.id for a in arts]),
        date_from=datetime(2026, 12, 16, 10, tzinfo=KST), date_to=datetime(2026, 12, 17, 10, tzinfo=KST),
        origin="auto", output_dir=str(run_dir), run_date="2026-12-17")
    state.save_pending(session, {"run_date": "2026-12-17", "at": "index",
                                 "reasons": ["섹션 수집: 불러오지 못한 섹션: Finance"]})
    return tmp_path


def test_home_page_shows_the_held_run_and_links_to_its_review(held):
    client = TestClient(main.app)            # no lifespan: no browser is started
    page = client.get("/")
    assert page.status_code == 200
    assert "검수 대기" in page.text and "/review-index/held-1" in page.text
    assert "Finance" in page.text
    assert client.get("/review-index/held-1").status_code == 200
    assert client.get("/api/classification/held-1").status_code == 200


def test_home_page_is_unchanged_when_nothing_is_waiting(held):
    state.clear_pending()
    main.sessions.clear()
    assert "검수 대기" not in TestClient(main.app).get("/").text


async def test_confirming_in_the_app_builds_in_the_archive_and_delivers(held):
    main.load_pending_review()
    await clipper._finalize_task("held-1")
    session = main.sessions["held-1"]
    assert session.status == SessionStatus.DONE, session.error
    assert str(held / "archive" / "2026-12-17") in session.zip_path      # not the 24h folder
    delivered = sorted(p.suffix for p in (held / "share" / "2026-12-17").iterdir())
    assert delivered == [".docx", ".pdf", ".zip"]
    assert state.load_pending() is None
    assert state.read_status()["status"] == "delivered"
    assert state.ledger_seen() == {"a0", "a1", "a2"}
