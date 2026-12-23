"""Keeping up with new Claude versions: finding, trying, switching, going back.

The real SDK talks to a stand-in for the API on 127.0.0.1, so these also show
that the requests have the right shape. The version numbers are made up.
"""
import asyncio
import importlib.util
import json
import re
import threading
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient

from app import main
from app.config import DEFAULT_CLAUDE_MODEL, Settings, settings
from app.models.schemas import ArticleInfo, ArticleWithContent, SessionState, SessionStatus
from app.services import (checkup, claude_models as cm, eval_store, learned, llm_classifier as lc,
                          llm_usage, model_trial, taxonomy)

_REAL_REFRESH = cm._refresh         # conftest switches it off for everyone else
OLD, NEW, NEWEST = "claude-sonnet-80", "claude-sonnet-81", "claude-sonnet-82"
KEEP = {k[1] for k in model_trial.KEEP}


class FakeApi:
    """/v1/models, /v1/messages and the pricing page."""

    def __init__(self):
        self.models: dict[str, dict] = {}
        self.prices: dict[str, tuple[float, float, float]] = {}
        self.score = {}                     # model id -> function(title) -> 0..3
        self.stop = lambda titles: None     # a stop_reason for a request about these titles
        self.lists: list[dict] = []         # query of each model list request
        self.messages: list[tuple[str, str, list[str]]] = []     # (model, what, titles)
        self.agents: set[str] = set()
        api = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def reply(self, status, body, kind="application/json"):
                data = body.encode() if isinstance(body, str) else json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                url = urlsplit(self.path)
                if url.path == "/pricing.md":
                    api.agents.add(self.headers["User-Agent"])
                    return self.reply(200, api.pricing_page(), "text/markdown")
                query = parse_qs(url.query)
                api.lists.append(query)
                wanted = query.get("lifecycle[]") or ["active", "deprecated"]
                rows = sorted((m for m in api.models.values() if m["lifecycle"] in wanted),
                              key=lambda m: m["created_at"], reverse=True)
                self.reply(200, {"data": rows, "has_more": False, "first_id": None, "last_id": None})

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                status, answer = api.answer(body)
                self.reply(status, answer)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, args=(0.01,), daemon=True).start()

    def add(self, mid, name, day, line="sonnet", price=(2.0, 10.0, 0.1), lifecycle="active", retires=None):
        self.models[mid] = {
            "type": "model", "id": mid, "display_name": f"Claude {name}", "line": line,
            "created_at": f"2031-01-{day:02d}T00:00:00Z", "lifecycle": lifecycle,
            "deprecated_at": None, "retires_at": retires, "max_tokens": 64000, "max_input_tokens": 1000000}
        if price:
            self.prices[name] = price

    def pricing_page(self) -> str:
        rows = "\n".join(f"| Claude {n} | ${i:g} / MTok | ${i * 1.25:g} / MTok | ${i * 2:g} / MTok "
                         f"| ${c:g} / MTok | ${o:g} / MTok |" for n, (i, o, c) in self.prices.items())
        return ("# Pricing\n\n| Model | Base input tokens | 5m cache writes | 1h cache writes "
                "| Cache hits and refreshes | Output tokens |\n| :-- | :-- | :-- | :-- | :-- | :-- |\n" + rows + "\n")

    def answer(self, body) -> tuple[int, dict]:
        model, content = body["model"], body["messages"][0]["content"]
        text = content if isinstance(content, str) else "".join(b["text"] for b in content)
        fields = body["output_config"]["format"]["schema"]["properties"]
        if "picks" in fields:
            what, found = "triage", re.findall(r"^\[(\d+)\] (.*?) \| ", text, re.M)
        else:
            what, found = "classify", re.findall(r"^\[(\d+)\] 제목: (.*)$", text, re.M)
        titles = [t for _, t in found]
        self.messages.append((model, what, titles))
        if self.models.get(model, {}).get("lifecycle", "retired") == "retired":
            return 404, {"type": "error", "error": {"type": "not_found_error", "message": f"model: {model}"}}
        score = self.score.get(model, lambda t: 3 if t in KEEP or "중요" in t else 0)
        reply = ({"picks": [{"n": int(n), "r": "이유", "s": score(t)} for n, t in found if score(t)]}
                 if what == "triage" else {"items": [{"n": int(n), "c": "exit", "t": 2} for n, _ in found]})
        stop = self.stop(titles)
        return 200, {"id": "msg_1", "type": "message", "role": "assistant", "model": model,
                     "content": [] if stop else [{"type": "text", "text": json.dumps(reply)}],
                     "stop_reason": stop or "end_turn", "stop_sequence": None,
                     "usage": {"input_tokens": 100, "output_tokens": 10}}

    def used(self) -> list[str]:
        """The models that got a request, in order of appearance."""
        return list(dict.fromkeys(m for m, _, _ in self.messages))


@pytest.fixture
def api(monkeypatch, tmp_path):
    fake = FakeApi()
    fake.add(OLD, "Sonnet 80", 1)
    monkeypatch.setenv("ANTHROPIC_BASE_URL", fake.url)
    for name in ("NO_PROXY", "no_proxy"):
        monkeypatch.setenv(name, "127.0.0.1")
    monkeypatch.setattr(cm, "_refresh", _REAL_REFRESH)
    monkeypatch.setattr(cm, "PRICING_URL", fake.url + "/pricing.md")
    monkeypatch.setattr(lc, "_UNSUPPORTED", {})
    monkeypatch.setattr(lc, "RECOMMEND_RETRY_WAIT", 0)
    monkeypatch.setattr(lc, "CLASSIFY_RETRY_WAIT", 0)
    monkeypatch.setattr(eval_store, "eval_dir", lambda: tmp_path)
    monkeypatch.setattr(settings, "ANTHROPIC_API_KEY", "sk-test")
    monkeypatch.setattr(settings, "CLAUDE_MODEL", OLD)
    monkeypatch.setattr(settings, "RECOMMEND_MODEL", "")
    monkeypatch.setattr(settings, "CLAUDE_AUTO_UPDATE", True)
    yield fake
    fake.server.shutdown()
    fake.server.server_close()


def _articles(n: int, mark: str = "중요") -> list[ArticleInfo]:
    return [ArticleInfo(id=f"a{i}", title=f"{mark} 기사 {i}", url="", category="", subcategory="Deal",
                        summary="요약") for i in range(n)]


def _confirmed(picked: list[str], kept: list[str], n: int = 40) -> None:
    """A past run: what the model picked and what the person kept."""
    eval_store.save("recommend", {
        "taxonomy": taxonomy.VERSION, "max_count": None, "picked": picked, "failed": [],
        "articles": [{"id": f"a{i}", "title": f"기사 {i:02d}", "section": "Deal", "summary": ""} for i in range(n)]})
    eval_store.save("select_final", {"taxonomy": taxonomy.VERSION, "selected": kept})


def _ids(*numbers) -> list[str]:
    return [f"a{i}" for i in numbers]


def _later(**span) -> None:
    """Make the last look, and everything decided then, that much older."""
    st = cm._load()
    back = lambda s: (datetime.fromisoformat(s) - timedelta(**span)).isoformat() if s else s   # noqa: E731
    st["checked_at"] = back(st["checked_at"])
    for entry in (*st["held"].values(), *st["steps"].values()):
        entry["at"] = back(entry["at"])
    cm._save(st)


# --- a new version ----------------------------------------------------------------

async def test_a_newer_version_is_tried_and_then_used(api):
    api.add(NEW, "Sonnet 81", 2)
    api.add("claude-opus-90", "Opus 90", 9, line="opus")         # another line is no successor
    run = llm_usage.start_run()

    s = await cm.check()

    assert cm.active() == NEW == cm.triage() and settings.CLAUDE_MODEL == OLD
    assert s["kind"] == "ok" and s["undo"] == {"id": OLD, "name": "Sonnet 80"} and "Sonnet 80에서 바꿨어요" in s["text"]
    assert api.used() == [NEW] and {w for _, w, _ in api.messages} == {"triage", "classify"}
    assert run.total_tokens == 0 and not list(eval_store.eval_dir().iterdir())      # no trace in the run
    assert cm.take_news() == ["AI 모델을 새 버전으로 바꿨습니다: Sonnet 80 → Sonnet 81"]
    assert cm.take_news() == []                                  # told once
    # Asked for the retired ones too, and gave the pricing page nothing but a neutral name.
    assert set(api.lists[0]["lifecycle[]"]) == {"active", "deprecated", "retired"}
    assert api.agents == {"clipper-price-check/1.0"}


async def test_one_look_a_day_unless_asked(api):
    await cm.check()
    await asyncio.gather(cm.check(), cm.check())
    assert len(api.lists) == 1
    _later(hours=21)
    await asyncio.gather(cm.check(), cm.check())                 # the second one finds it done
    assert len(api.lists) == 2
    s = await cm.check(force=True)
    assert len(api.lists) == 3 and s["text"].startswith("최신 버전이에요") and not api.messages


async def test_later_versions_are_followed_step_by_step(api):
    api.add(NEW, "Sonnet 81", 2)
    await cm.check()
    api.add(NEWEST, "Sonnet 82", 3)
    _later(days=1)
    await cm.check()
    assert cm.active() == NEWEST


@pytest.mark.parametrize("price, reason", [((3.0, 15.0, 0.3), "단가가 더 높음"), (None, "단가를 확인하지 못함")])
async def test_a_dearer_version_is_left_for_the_person_to_decide(api, price, reason):
    api.add(NEW, "Sonnet 81", 2, price=price)
    s = await cm.check()
    assert cm.active() == OLD and not api.messages               # not even tried
    assert s["newer"] == {"id": NEW, "name": "Sonnet 81"} and reason in s["text"]
    assert len(cm.take_news()) == 1
    _later(days=1)
    await cm.check()
    assert cm.take_news() == []


async def test_a_version_that_picks_badly_is_passed_over(api):
    api.add(NEW, "Sonnet 81", 2)
    api.add(NEWEST, "Sonnet 82", 3)
    api.score[NEWEST] = lambda t: 0                              # finds nothing worth keeping
    await cm.check()
    assert cm.active() == NEW                                    # the next one down will do

    _later(days=1)
    s = await cm.check()
    assert cm.active() == NEW and s["newer"]["id"] == NEWEST and "제대로 고르지 못함" in s["text"]
    tries = len(api.messages)
    _later(days=1)
    await cm.check()
    assert len(api.messages) == tries                            # a trial costs money: not every day
    _later(days=7)
    api.score.clear()
    await cm.check()
    assert cm.active() == NEWEST


async def test_a_version_that_keeps_everything_is_passed_over_too(api):
    api.add(NEW, "Sonnet 81", 2)
    api.score[NEW] = lambda t: 3
    assert "제대로 고르지 못함" in (await cm.check())["text"] and cm.active() == OLD


@pytest.mark.parametrize("before, now, ok", [
    (range(20), range(18), True),           # 2 of 20 missed
    (range(20), range(12), False),          # 8 of 20 missed
    (range(10), range(10), True),           # the version that day missed as many
    (range(20), range(40), True),           # twice as many picks is still a choice
    (range(16), range(41), False),          # more than that is not
])
async def test_the_last_confirmed_day_is_replayed(api, before, now, ok):
    _confirmed(_ids(*before), _ids(*range(20)), n=60)
    api.add(NEW, "Sonnet 81", 2)
    chosen = {f"기사 {i:02d}" for i in now}
    api.score[NEW] = lambda t: 3 if t in KEEP | chosen else 0
    s = await cm.check()
    assert cm.active() == (NEW if ok else OLD), s["text"]
    if ok:
        assert f"확정 기사 20건 중 {min(20, len(now))}건 그대로" in cm.take_news()[0]


# --- the person decides ------------------------------------------------------------

async def test_with_following_off_the_version_stays(api, monkeypatch):
    monkeypatch.setattr(settings, "CLAUDE_AUTO_UPDATE", False)
    api.add(NEW, "Sonnet 81", 2)
    s = await cm.check()
    assert cm.active() == OLD and not api.messages
    assert s["newer"]["id"] == NEW and "새 버전(Sonnet 81)이 나와 있어요" in s["text"]

    monkeypatch.setattr(settings, "CLAUDE_AUTO_UPDATE", True)    # changed their mind
    _later(days=1)
    await cm.check()
    assert cm.active() == NEW
    monkeypatch.setattr(settings, "CLAUDE_AUTO_UPDATE", False)   # and back
    assert cm.active() == OLD


async def test_the_triage_model_follows_its_own_line(api, monkeypatch):
    api.add("claude-haiku-70", "Haiku 70", 1, line="haiku")
    api.add("claude-haiku-71", "Haiku 71", 2, line="haiku")
    monkeypatch.setattr(settings, "RECOMMEND_MODEL", "claude-haiku-70")
    await cm.check()
    assert cm.active() == OLD and cm.triage() == "claude-haiku-71"


def test_the_page_offers_one_version_per_line(api, monkeypatch):
    """The one in use for its own line, the newest known one for the others."""
    shipped = {line: next(k[0] for k in cm._KNOWN if k[1] == line) for line, _ in cm.LINES}
    monkeypatch.setattr(settings, "CLAUDE_MODEL", next(k[0] for k in cm._KNOWN if k[1] == "haiku"))
    assert [c[0] for c in cm.choices()] == list(shipped.values())

    monkeypatch.setattr(settings, "CLAUDE_MODEL", OLD)
    api.add("claude-opus-90", "Opus 90", 9, line="opus")
    asyncio.run(cm.check())                                      # none of the shipped ones is left
    names = [c[1] for c in cm.choices()]
    assert names[:2] == ["Sonnet 80", "Opus 90"]


# --- retirement ------------------------------------------------------------------------

@pytest.mark.parametrize("follow", [True, False])
async def test_a_model_retired_mid_run_is_replaced_for_every_batch(api, monkeypatch, follow):
    monkeypatch.setattr(settings, "CLAUDE_AUTO_UPDATE", follow)
    await cm.check()
    _later(hours=2)
    api.models[OLD]["lifecycle"] = "retired"
    api.add(NEW, "Sonnet 81", 2, price=(3.0, 15.0, 0.3))         # dearer, but there is no other
    run = llm_usage.start_run()

    recs = await lc.recommend_articles(_articles(100))           # five batches at once

    assert len(recs) == 100 and all(r.recommended and not r.failed for r in recs)
    assert len(api.lists) == 2 and cm.active() == NEW            # one lookup for all five
    assert run.summary()["models"] == [NEW] and run.summary()["stages"]["recommend"]["calls"] == 5
    assert eval_store.load("recommend")[0]["model"] == NEW
    assert "종료되어 바꿨습니다" in cm.take_news()[0]
    placed = await lc.classify_articles([ArticleWithContent(info=a, content="본문") for a in _articles(3)])
    assert not placed.is_fallback and len(api.lists) == 2


async def test_the_live_log_says_that_the_model_was_replaced(api, monkeypatch):
    from app.routers import clipper
    session = SessionState(session_id="s1", articles=_articles(5))
    monkeypatch.setattr(clipper, "_get_sessions", lambda: {"s1": session})
    api.models[OLD]["lifecycle"] = "retired"
    api.add(NEW, "Sonnet 81", 2)
    await clipper._recommend_task("s1")
    assert session.status == SessionStatus.RECOMMEND_DONE and not session.error
    assert session.progress_messages[1] == "쓰던 AI 모델이 종료되어 바꿨습니다: Sonnet 80 → Sonnet 81"
    assert "추천 완료: 5/5개" in session.progress_messages[2]


@pytest.mark.parametrize("old", ["claude-sonnet-4-20250514", "claude-sonnet-4-5", "claude-3-5-sonnet-20241022"])
def test_an_env_from_the_first_versions_of_this_program_still_works(monkeypatch, old):
    monkeypatch.setattr(settings, "CLAUDE_MODEL", old)           # before any look, and offline
    assert cm.active() == cm.successor(old) == DEFAULT_CLAUDE_MODEL
    assert cm.status()["name"] == cm.name(DEFAULT_CLAUDE_MODEL)


async def test_a_retired_model_outside_every_line_is_replaced_like_the_default(api, monkeypatch):
    api.add("claude-first-1", "First 1", 1, line=None, lifecycle="retired")
    monkeypatch.setattr(settings, "CLAUDE_MODEL", "claude-first-1")
    recs = await lc.recommend_articles(_articles(5))
    assert not any(r.failed for r in recs) and cm.active() == OLD


async def test_nothing_is_guessed_for_a_model_nobody_knows(api, monkeypatch):
    monkeypatch.setattr(settings, "CLAUDE_MODEL", "claude-typo-1")
    recs = await lc.recommend_articles(_articles(5))
    assert all(r.failed for r in recs) and set(api.used()) == {"claude-typo-1"}
    s = cm.status()
    assert s["kind"] == "error" and "목록에 없는" in s["text"]


async def test_a_retirement_date_is_shown(api, monkeypatch):
    monkeypatch.setattr(settings, "CLAUDE_AUTO_UPDATE", False)
    api.models[OLD].update(lifecycle="deprecated", retires_at="2031-03-01T00:00:00Z")
    assert "2031년 3월 1일에 종료" in (await cm.check())["text"]


async def test_a_step_never_leads_back_to_a_retired_version(api):
    api.add(NEW, "Sonnet 81", 2)
    await cm.check()
    api.models[NEW]["lifecycle"] = "retired"                     # withdrawn before the older one
    _later(days=1)
    await cm.check()
    assert cm.active() == OLD


def test_a_newer_copy_of_the_program_knows_a_model_the_last_list_did_not(api):
    asyncio.run(cm.check())
    st = cm._load()
    shipped = cm._KNOWN[0][0]
    assert cm._find(st, shipped).lifecycle == "retired"          # listed as gone at that look
    st["models"] = [m for m in st["models"] if m["id"] != shipped]
    assert cm._find(st, shipped).lifecycle == "active"           # simply newer than the look


# --- when something is wrong ----------------------------------------------------------

async def test_a_failed_look_changes_nothing_and_says_so(api):
    api.server.shutdown()
    api.server.server_close()
    s = await cm.check()
    assert cm.active() == OLD and s["kind"] == "warn" and "인터넷" in s["text"]
    assert cm._load()["checked_at"] == ""                        # so the next hour tries again


async def test_a_damaged_state_file_starts_over(api):
    cm.file_path().write_text('{"steps": [1, 2], "held": "x", "models": [{"bad": 1}]', encoding="utf-8")
    assert cm.active() == OLD and cm.status()["kind"] == "info"
    cm.file_path().write_text('{"steps": [1, 2], "held": "x", "models": [{"bad": 1}]}', encoding="utf-8")
    assert cm.active() == OLD
    await cm.check()
    assert cm.status()["kind"] == "ok"


# --- prices --------------------------------------------------------------------------------

def test_the_pricing_table_is_read_as_published():
    page = """
| Plan | Seats |
| --- | --- |
| Team | 5 |

| Model | Base input tokens | 5m cache writes | 1h cache writes | Cache hits and refreshes | Output tokens |
| :---- | :---- | :---- | :---- | :---- | :---- |
| Claude Sonnet 81 | $2 / MTok | $2.50 / MTok | $4 / MTok | $0.10 / MTok<sup>2</sup> | $10 / MTok |
| Claude Opus 4 ([retired](https://example.com/a)) | $15 / MTok | $18.75 / MTok | $30 / MTok | $1.50 / MTok | $75 / MTok |
| Claude Haiku 71 (for prompts up to 100,000 tokens) | $0.10 / MTok | $0.125 / MTok | $0.20 / MTok | $0.01 / MTok | $0.50 / MTok |
| Claude Haiku 71 (for prompts over 100,000 tokens) | $0.50 / MTok | $0.625 / MTok | $1 / MTok | $0.05 / MTok | $2.50 / MTok |
| Claude Odd 1 | contact sales | - | - | - | - |
| Claude Odd 2 | $5 / MTok | $1 / MTok | $1 / MTok | $9 / MTok | $1 / MTok |

| Model | Batch input | Batch output |
| --- | --- | --- |
| Claude Sonnet 81 | $1 / MTok | $5 / MTok |
"""
    assert cm.parse_prices(page) == {"sonnet 81": (2.0, 10.0, 0.10), "opus 4": (15.0, 75.0, 1.50),
                                     "haiku 71": (0.10, 0.50, 0.01)}
    assert cm.parse_prices("# moved\n\nSee elsewhere.") == {}


async def test_a_published_price_wins_over_the_built_in_one(api):
    mid, line, name, _ = cm._KNOWN[0]
    assert cm.price(mid) == cm._KNOWN[0][3]
    api.add(mid, name, 5, price=(1.0, 4.0, 0.05))
    await cm.check()
    assert cm.price(mid) == (1.0, 4.0, 0.05) and cm.price("claude-nobody-1") is None


# --- answers that cannot be used ------------------------------------------------------------

@pytest.mark.parametrize("reason", ["refusal", "schema_enforcement_failed", "max_tokens"])
async def test_one_awkward_article_costs_only_its_neighbours(api, reason):
    api.stop = lambda titles: reason if "중요 기사 7" in titles else None
    recs = await lc.recommend_articles(_articles(40))
    assert [r.article_id for r in recs if r.failed] == _ids(5, 6, 7, 8, 9)
    assert all(r.recommended for r in recs)

    placed = await lc.classify_articles([ArticleWithContent(info=a, content="본문") for a in _articles(20)])
    assert not placed.is_fallback and placed.unclassified_count == 8        # the group it was in


async def test_the_eval_tool_compares_a_model_and_leaves_no_records(api, capsys):
    where = Path(__file__).parents[1] / "tools" / "eval_llm.py"
    spec = importlib.util.spec_from_file_location("eval_llm", where)
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)

    path_of = {code: path for path, code in learned.placement_to_code().items()}
    _confirmed(_ids(*range(20)), _ids(*range(20)))
    eval_store.save("classify", {
        "taxonomy": taxonomy.VERSION, "placement": dict.fromkeys(_ids(0, 1, 2, 3), "bank"),
        "articles": [{"id": f"a{i}", "title": f"기사 {i}", "section": "Deal", "content": "본문"} for i in range(4)]})
    eval_store.save("index_final", {
        "taxonomy": taxonomy.VERSION,
        "placement": {**dict.fromkeys(_ids(0, 1, 2), path_of["exit"]), "a3": path_of["bank"]}})
    records = sorted(eval_store.eval_dir().iterdir())
    api.add(NEW, "Sonnet 81", 2)
    api.score[NEW] = lambda t: 3 if t < "기사 10" else 0          # half of what was kept

    await tool.eval_recommend(5, NEW)
    assert "100% /  100% |    100% /   50%" in capsys.readouterr().out
    await tool.eval_classify(5, NEW)                             # the stand-in files everything under exit
    assert "합계" in (out := capsys.readouterr().out) and out.rstrip().endswith("25% |      75%")
    assert api.used() == [NEW] and sorted(eval_store.eval_dir().iterdir()) == records


# --- where it shows --------------------------------------------------------------------------

@pytest.fixture
def page(api, monkeypatch, tmp_path):
    from app.routers import setup as setup_router
    saved = {name: getattr(settings, name) for name in Settings.model_fields}
    path = tmp_path / ".env"
    path.write_text("ANTHROPIC_API_KEY=sk-test\n", encoding="utf-8")      # saving reads the file again
    monkeypatch.setattr(setup_router, "env_file", lambda: path)
    monkeypatch.setattr(settings, "ONBOARDED", True)
    # A context manager would start the app's own daily look; these ask for it.
    yield TestClient(main.app, client=("127.0.0.1", 50123)), path
    for name, value in saved.items():
        object.__setattr__(settings, name, value)


def test_the_settings_page_shows_the_version_and_the_way_back(api, page):
    client, env = page
    api.add(NEW, "Sonnet 81", 2)
    got = client.post("/api/setup/models/check", json={}).json()
    assert got["ok"] and got["id"] == NEW
    html = client.get("/setup").text
    assert re.search(rf'value="{NEW}" checked', html) and "이전 버전(Sonnet 80) 쓰기" in html
    assert re.search(r'id="auto-model"[^>]* checked', html)

    # going back pins the old version
    assert client.post("/api/setup", json={"CLAUDE_MODEL": OLD, "CLAUDE_AUTO_UPDATE": False}).json()["ok"]
    assert "CLAUDE_AUTO_UPDATE=false" in env.read_text(encoding="utf-8") and cm.active() == OLD
    html = client.get("/setup").text
    assert re.search(rf'value="{OLD}" checked', html) and not re.search(r'id="auto-model"[^>]* checked', html)
    assert "최신 버전이에요" not in html
    assert f'data-use="{NEW}"' in html                           # and the way forward again
    # a form without the switch leaves it alone
    client.post("/api/setup", json={"AUTO_RUN_TIME": "09:30"})
    assert settings.CLAUDE_AUTO_UPDATE is False


def test_a_version_that_was_held_back_can_be_taken(api, page):
    client, _ = page
    api.add(NEW, "Sonnet 81", 2, price=(3.0, 15.0, 0.3))
    client.post("/api/setup/models/check", json={})
    assert f'data-use="{NEW}"' in client.get("/setup").text
    client.post("/api/setup", json={"CLAUDE_MODEL": NEW})
    assert cm.active() == NEW and settings.CLAUDE_AUTO_UPDATE is True


def test_checking_needs_a_key_and_a_page_of_our_own(api, page, monkeypatch):
    client, _ = page
    # what another website can send without this server's leave
    for kind in ("text/plain", "application/x-www-form-urlencoded"):
        assert client.post("/api/setup/models/check", content="{}", headers={"Content-Type": kind}).status_code == 422
    assert client.post("/api/setup/models/check").status_code == 422 and not api.lists
    monkeypatch.setattr(settings, "ANTHROPIC_API_KEY", "")
    assert client.post("/api/setup/models/check", json={}).status_code == 400


async def test_the_environment_check_has_a_row_for_the_model(api):
    api.add(NEW, "Sonnet 81", 2, price=None)
    await cm.check()
    row = checkup._model()
    assert row.status == "info" and row.detail.startswith("Sonnet 80 · 새 버전(Sonnet 81)") and row.fix


def test_the_run_report_names_the_model_and_no_false_price():
    from app.auto import runner
    rep = {"status": "delivered", "run_date": "2031-01-02", "reasons": [], "warnings": [], "elapsed_seconds": 60,
           "usage": {"total_tokens": 1200, "cost_usd_estimate": 0, "models": [cm._KNOWN[0][0], "claude-new-1"]}}
    line = next(ln for ln in runner._message(rep)[1].splitlines() if ln.startswith("AI 사용량"))
    assert line == f"AI 사용량: 1,200 토큰 · {cm._KNOWN[0][2]} · claude-new-1"
