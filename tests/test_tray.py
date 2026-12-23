"""The tray icon: Clawd's frames, and what the icon says about running work."""
import io
import os
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

os.environ.setdefault("PYSTRAY_BACKEND", "dummy")    # no desktop in CI

from app import tray  # noqa: E402

pystray = pytest.importorskip("pystray")


@pytest.mark.parametrize("frame", tray.FRAMES)
@pytest.mark.parametrize("badge", [None, "done", "attention", "error"])
def test_every_frame_is_a_16_by_16_grid(frame, badge):
    rows = tray.clawd_grid(frame, badge)
    assert len(rows) == 16 and all(len(r) == 16 for r in rows)
    body = "".join(rows)
    assert body.count("k") in (2, 4)            # two eyes (1 or 2 pixels tall)


def test_walk_frames_move_different_legs():
    w1, w2 = tray.clawd_grid("walk1"), tray.clawd_grid("walk2")
    assert w1[12] != w2[12] and w1[:12] == w2[:12]


def test_the_icon_carries_crisp_small_sizes():
    from PIL import Image
    img = tray.icon_image("idle", "done")
    buf = io.BytesIO()
    img.save(buf, format="ICO")                 # what pystray does with it
    ico = Image.open(io.BytesIO(buf.getvalue()))
    sizes = sorted(ico.info["sizes"])
    assert (16, 16) in sizes and (32, 32) in sizes and (48, 48) in sizes
    ico.size = (16, 16)
    small = ico.convert("RGBA")
    # Pixel-exact, not a blurred downscale: only the palette's colours appear.
    colours = {c for _, c in small.getcolors(256)}
    allowed = set(tray._PALETTE.values()) | set(tray._BADGES.values()) | {(0, 0, 0, 0)}
    assert colours <= allowed


def _session(sid, status, label="", percent=0, error=None):
    return SimpleNamespace(session_id=sid, status=SimpleNamespace(value=status),
                           progress=SimpleNamespace(label=label, percent=percent), error=error)


@pytest.fixture
def icon(monkeypatch):
    sessions = {}
    t = tray.Tray("http://localhost:8000", on_quit=lambda: None, sessions=lambda: sessions)
    sent = []
    monkeypatch.setattr(t, "notify", lambda title, msg: sent.append((title, msg)))
    t.icon.update_menu = lambda: None
    return t, sessions, sent


def test_a_running_job_walks_and_shows_progress(icon):
    t, sessions, sent = icon
    sessions["s1"] = _session("s1", "crawling", "기사 수집", 42)
    t.poll(0)
    assert t._frame == ("walk1", None)
    t.poll(1)
    assert t._frame == ("walk2", None)
    assert "기사 수집 42%" in t.icon.title and t._status == "기사 수집 42%"
    assert sent == []                            # nothing to announce yet


def test_finishing_announces_and_points_the_next_open_at_the_result(icon, monkeypatch):
    t, sessions, sent = icon
    sessions["s1"] = _session("s1", "finalizing", "파일 만들기", 90)
    t.poll(0)
    sessions["s1"] = _session("s1", "done")
    t.poll(1)
    assert sent == [("클리핑 완료!", "PDF·DOCX·ZIP 파일이 준비됐어요.")]
    assert t._frame == ("happy", "done") and t._focus == "/result/s1"

    opened = []
    monkeypatch.setattr(tray.webbrowser, "open", opened.append)
    t._open()
    assert opened == ["http://localhost:8000/result/s1"]
    assert t._frame == ("idle", None) and t._focus == "/"


def test_errors_are_announced_with_the_reason(icon):
    t, sessions, sent = icon
    sessions["s1"] = _session("s1", "generating")
    t.poll(0)
    sessions["s1"] = _session("s1", "error", error="더벨 로그인 실패")
    t.poll(1)
    assert sent == [("문제가 생겼어요", "더벨 로그인 실패")] and t._badge == "error"


def test_sessions_seen_for_the_first_time_are_not_announced(icon):
    t, sessions, sent = icon
    sessions["held"] = _session("held", "review_ready")   # e.g. an unattended run's hand-off
    t.poll(0)
    assert sent == [] and t._frame == ("idle", None)


def test_quitting_during_a_job_asks_first(icon, monkeypatch):
    t, sessions, _ = icon
    quit_calls = []
    t._on_quit = lambda: quit_calls.append(1)
    t.icon.stop = lambda: None
    sessions["s1"] = _session("s1", "crawling")
    from app.utils import console
    monkeypatch.setattr(console, "message_box", lambda *a, **k: False)
    t._quit()
    assert quit_calls == []
    monkeypatch.setattr(console, "message_box", lambda *a, **k: True)
    t._quit()
    assert quit_calls == [1]


# --- the daily unattended run, which is another process ----------------------------------
def _ended(status, minutes_ago=1, **more):
    at = datetime.now(timezone.utc) - timedelta(minutes=minutes_ago)
    return {"status": status, "finished": at.isoformat(), "counts": {"fetched": 32}, **more}


@pytest.fixture
def daily(icon, monkeypatch, tmp_path):
    """The icon, with the unattended run scripted: daily.now = what is true about it."""
    from app.config import settings
    monkeypatch.setattr(settings, "STATE_DIR", tmp_path)
    t, _, sent = icon
    box = SimpleNamespace(now={}, tray=t, sent=sent)
    t._daily = lambda: box.now
    return box


def test_an_unattended_run_shows_on_the_icon_and_is_announced_once(daily):
    t = daily.tray
    daily.now = {"running": {"label": "기사 목록을 모으는 중", "percent": 23}, "next": "내일(목) 10:10"}
    t.poll_daily(); t.poll(0)
    assert t._status == "자동 클리핑 · 기사 목록을 모으는 중 23%" and t._frame == ("walk1", None)
    assert t._next == "내일(목) 10:10" and daily.sent == []

    daily.now = {"last": _ended("delivered"), "next": "내일(목) 10:10"}
    t.poll_daily(); t.poll_daily(); t.poll(1)
    assert daily.sent == [("오늘 자동 클리핑을 마쳤어요", "기사 32건을 정리했어요. 눌러서 확인해 보세요.")]
    assert t._frame == ("happy", "done") and t._focus == "/"


def test_a_failed_unattended_run_says_why(daily):
    daily.now = {"last": _ended("failed", reasons=["더벨 로그인 실패 — 비밀번호"])}
    daily.tray.poll_daily()
    assert daily.sent == [("자동 클리핑을 끝내지 못했어요", "더벨 로그인 실패 — 비밀번호")]
    assert daily.tray._badge == "error"


def test_retries_are_announced_once(daily):
    t = daily.tray
    daily.now = {"last": _ended("failed", minutes_ago=3, reasons=["더벨 접속: 끊김"]), "retry": "10:26"}
    t.poll_daily()
    assert daily.sent == [("자동 클리핑을 끝내지 못했어요", "더벨 접속: 끊김\n10:26쯤 다시 해볼게요.")]
    daily.now = {"last": _ended("failed", minutes_ago=2, reasons=["더벨 접속: 끊김"], repeated=True),
                 "retry": "10:41"}
    t.poll_daily()
    assert len(daily.sent) == 1                    # still trying: nothing new to say
    daily.now = {"last": _ended("failed", minutes_ago=1, reasons=["더벨 접속: 끊김"], repeated=True)}
    t.poll_daily()
    assert len(daily.sent) == 2                    # given up


def test_old_results_are_not_announced(daily):
    daily.now = {"last": _ended("delivered", minutes_ago=200)}
    daily.tray.poll_daily()                       # first look, e.g. right after an update
    assert daily.sent == []
    daily.now = {"last": _ended("failed", minutes_ago=60 * 20)}
    daily.tray.poll_daily()                       # yesterday's, seen this morning
    assert daily.sent == []
    daily.now = {"last": _ended("skipped")}
    daily.tray.poll_daily()
    assert daily.sent == [] and daily.tray._badge is None
