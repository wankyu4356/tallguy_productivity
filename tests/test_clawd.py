"""Clawd: his drawings, acts and lines, his life on the desktop, and how the app
and he keep in touch. Nothing here opens a window or starts a program."""
import hashlib
import json
import random
import re
import shutil
import subprocess
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.clawd import art, bubble, companion, pet as life, prefs, voice
from app.clawd.actor import Actor, acts

ROOT = Path(__file__).resolve().parent.parent
PAGE_SCRIPTS = ROOT / "app" / "static" / "js"
EVERY_ACT = [(group, name) for group in ("acts", "enter", "leave") for name in acts()[group]]
LINES = voice.book()["lines"]


class Dice(random.Random):
    """The same throws in Python and in JavaScript (clawd_twin.js)."""

    def __init__(self, n):
        super().__init__()
        self.n = n

    def random(self):
        self.n = self.n * 16807 % 2147483647
        return self.n / 2147483647

    def choice(self, seq):
        return seq[int(self.random() * len(seq))]

    def uniform(self, a, b):
        return a + (b - a) * self.random()

    def randint(self, a, b):
        return a + int(self.random() * (b - a + 1))

    def shuffle(self, x):
        for i in range(len(x) - 1, 0, -1):
            j = int(self.random() * (i + 1))
            x[i], x[j] = x[j], x[i]


# --- drawings, acts, lines ----------------------------------------------------------------
def test_every_drawing_is_a_clean_grid():
    known = set(art.art()["colors"]) | {"."}
    for group in ("props", "hats", "wear", "items", "signs", "puffs"):
        for name, drawing in art.art()[group].items():
            for rows in art.frames_of(drawing):
                assert len({len(r) for r in rows}) == 1, f"{group} {name}"
                assert set("".join(rows)) <= known, f"{group} {name}"


def _played(name, seed=1, group="acts", nth=1, still=False):
    """An act from its first to its last moment: the actor after every nth step."""
    a = Actor(Dice(seed), still)
    a.said, a.given, a.room = [], "apple", lambda forward: 60 if forward else 20
    a.speak = lambda what, ms: a.said.append(what)
    a.base = {"hat": "cap" if seed % 2 else None, "wear": "scarf" if seed % 2 else "cape"}
    a.reset()
    a.play(acts()[group][name]["steps"], name)
    for i in range(1500):
        if not a.busy:
            return
        a.tick(40)
        if i % nth == 0:
            yield a
    pytest.fail(f"{name} never ends")


@pytest.mark.parametrize("group,name", EVERY_ACT)
def test_every_act_can_be_played_to_its_end(group, name):
    a = None
    for a in _played(name, seed=3, group=group, nth=9):
        assert all(0 <= x < art.W and 0 <= y < art.H for x, y in art.frame(a.view()))
    if group == "leave":
        assert a.pose["hide"] or a.x > 55 or a.alt > 100, "he is still there"
    for what in a.said:
        for one in what if isinstance(what, list) else [what]:
            assert not one.startswith("@") or one[1:] in LINES, one


def test_every_kind_of_line_exists_and_is_asked_for():
    source = "\n".join(p.read_text(encoding="utf-8") for p in
                       [*(ROOT / "app" / "clawd").glob("*.py"), *PAGE_SCRIPTS.glob("*.js"),
                        *(ROOT / "app" / "templates").glob("*.html")] if p.name not in ("clawd-lines.js", "clawd-art.js"))
    asked = set(re.findall(r"""["'`]@([a-z][a-z0-9: ]*)["'`]""", source)) | set(re.findall(r"line: '([a-z ]+)'", source))
    assert {k for k in asked if not k.endswith(" ")} <= set(LINES)

    b = voice.book()
    asked |= {e["lines"] for e in b["calendar"] + b["clock"] if "lines" in e}
    asked |= set(re.findall(r"""["'`]([a-z][a-z0-9_ ]*)["'`]""", source))           # put together elsewhere
    asked |= {f"at {s}" for s in life.STAGES} | {f"eat {s}" for s in b["things"]["snacks"]}
    asked |= {f"page {p}" for p in re.findall(r'data-clawd-page="(\w+)"', source)} | set(life.GOOD + life.CALLS)
    assert set(LINES) <= asked, "nobody will ever hear these"
    assert {f"at {s}" for s in life.STAGES} | {f"eat {s}" for s in b["things"]["snacks"]} <= set(LINES)


def test_his_lines_are_short_and_his_fonts_have_every_letter():
    for key, lines in LINES.items():
        assert lines and len(set(lines)) == len(lines), key
        for line in lines:
            words = re.sub(r"\{\w+\}", "", line)
            assert set(re.findall(r"\{(\w+)\}", line)) <= {"percent", "section", "title", "time", "count"}, line
            assert len(line) <= 36, line
            for face in (bubble.SMALL, bubble.LARGE):
                own = bubble._fonts(face)[0]
                assert all(c.isspace() or bubble._font_of(c, face) is own for c in words), line
                assert len(bubble.wrapped(line, face)) <= 2, line


def test_he_has_plenty_to_say():
    assert sum(len(v) for v in LINES.values()) > 1000
    assert all(len(LINES[k]) >= 5 for k in ("chat", "trivia", "poke", "grab", "bye", "done", *(f"at {s}" for s in life.STAGES
                                                                                             if s in ("crawl", "fetch", "classify"))))


def test_what_is_in_his_menu_exists():
    for food in life.SNACKS:
        assert food in art.art()["props"]
    assert set(life.GAMES) <= set(acts()["acts"])
    assert set(life.CLOTHES) <= set(art.art()["hats"]) and set(life.EXTRAS) <= set(art.art()["wear"])
    finds = voice.book()["things"]["finds"]
    assert set(finds) <= set(art.art()["hats"]) and not set(finds) & set(life.CLOTHES)


def test_a_line_comes_back_only_after_all_the_others():
    v = voice.Voice(random.Random(5))
    for _ in range(3):
        heard = [v.pick("chat") for _ in LINES["chat"]]
        assert sorted(heard) == sorted(LINES["chat"])
    # what is not known is not said
    assert all("{" not in v.pick(k, percent=40) for k in LINES for _ in range(4))
    assert v.fill("'{title}'", {"title": "가" * 60}) == f"'{'가' * 23}…'"


def test_lunar_holidays_are_on_their_days():
    holidays = pytest.importorskip("holidays")
    for key, name in (("seollal", "설날"), ("chuseok", "추석")):
        for day in voice.book()["days"][key]:
            d = date.fromisoformat(day)
            official = holidays.country_holidays("KR", years=d.year)
            assert name in official.get(d, ""), f"{key} {day}"


@pytest.mark.parametrize("moment,topic", [
    ("2026-12-24T10:00", "on eve"), ("2026-12-25T10:00", "on christmas"), ("2027-02-06T10:00", "on seollal"),
    ("2026-12-31T23:50", "on yearend"), ("2027-01-01T00:10", "on newyear"), ("2026-12-23T12:10", "lunch"),
])
def test_he_knows_what_day_it_is(moment, topic):
    assert topic in voice.topics(datetime.fromisoformat(moment))


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")
def test_he_moves_and_talks_the_same_on_the_pages():
    """Two programs draw him, one in Python and one in JavaScript."""
    seed, nth = 7, 6
    days = ["2026-12-23T11:11:00", "2027-02-07T09:00:00", "2026-09-25T22:30:00", "2026-04-01T12:00:00", "2027-01-01T03:00:00"]
    r = subprocess.run(["node", str(ROOT / "tests" / "clawd_twin.js"), str(PAGE_SCRIPTS), str(seed), str(nth), *days],
                       capture_output=True, encoding="utf-8", timeout=120)
    assert r.returncode == 0, r.stderr
    theirs = json.loads(r.stdout)

    def near(v):
        return int((v + 0.5) // 1)

    for group, name in EVERY_ACT:
        seen, a = [], None
        for a in _played(name, seed, group, nth):
            g = art.frame(a.view())
            picture = "\n".join("".join(g.get((x, y), ".") for x in range(art.W)) for y in range(art.H))
            seen += [hashlib.md5(picture.encode()).hexdigest()[:10], near(a.x * 100), near(a.alt * 100), a.reach()]
        mine = {"seen": seen, "said": a.said, "now": near(a.now)}
        assert mine == theirs["acts"][f"{group}/{name}"], f"{group} {name}"

    v, long = voice.Voice(Dice(seed)), "가나다라마바사아자차카타파하 가나다라마바사아자차카타파하"
    assert theirs["lines"] == [v.pick(k, percent=42, title=long, section="인수·매각" if i else "") for k in LINES for i in range(3)]
    for day in days:
        now = datetime.fromisoformat(day)
        assert theirs["days"][day] == [voice.topics(now), voice.right_now(now), sorted(voice.tags(now))]


# --- his bubble ---------------------------------------------------------------------------------
@pytest.mark.parametrize("zoom", [1.0, 1.25, 1.5, 2.5])
def test_the_bubble_stays_on_the_screen(zoom):
    text, area = "'한빛바이오, 상장 예비심사 청구'… 재밌겠는데요?", (0, 0, 1280, 720)
    look = bubble.look(zoom)
    w, h = bubble.size(text, look)
    for middle in (5, 640, 1275):
        for top in (10, 400):
            x, y, tail, below = bubble.place(text, look, middle, top, top + 60, area)
            assert 0 <= x and x + w <= 1280 and 0 <= y and y + h <= 720
            assert below == (top == 10)
            assert bubble.draw(text, 9, look, tail, below).size == (w, h)


# --- his life on the desktop ----------------------------------------------------------------------
class Desk(life.World):
    def __init__(self):
        self.windows, self.mouse, self.looking = [], (1500, 200), False
        self.time = datetime(2026, 11, 3, 10, 20)

    def ledges(self):
        return self.windows

    def cursor(self):
        return self.mouse

    def watching(self):
        return self.looking

    def now(self):
        return self.time


class Clawd(life.Pet):
    """Him, with hands and a clock for the tests."""

    def __init__(self, seed=1, still=False, **known):
        self.kept, self.pages, self.heard = {}, [], []
        super().__init__(Desk(), {"met": True, "desktop": True, "size": "m", **known}, rng=random.Random(seed), still=still,
                         remember=lambda **changes: self.kept.update(changes), open_page=self.pages.append)

    def live(self, seconds, until=lambda: False):
        for _ in range(int(seconds * 30)):
            self.tick(33)
            if self.bubble and (not self.heard or self.heard[-1] != self.bubble.text):
                self.heard.append(self.bubble.text)
            if self.state in ("free", "air", "held"):
                assert -60 <= self.left <= 1920 and self.ground <= 1040 + 60 or self.state == "held"
            if until():
                return True
        return False

    def out(self, **how):
        self.come(**how)
        assert self.live(12, lambda: self.state == "free" and not self.actor.busy)
        return self

    def grab(self, x=None, y=None):
        x, y = x or self.middle, y or self.ground - 20
        self.press(x, y)
        self.live(0.1)
        self.drag(x + 20, y - 20)
        assert self.state == "held"

    def carry(self, x, y, seconds=0.4):
        (x0, y0), steps = self._trail[-1][1:], round(seconds * 30)
        for i in range(1, steps + 1):
            self.drag(x0 + (x - x0) * i / steps, y0 + (y - y0) * i / steps)
            self.live(0.034)


@pytest.mark.parametrize("seed", range(4))
def test_he_works_along_and_stays_on_the_screen(seed):
    c = Clawd(seed)
    c.come()
    for n, stage in enumerate(("start", "login", "crawl", "recommend", "fetch", "classify", "build")):
        c.work(stage, detail="Deal - 인수", percent=n * 15, run="a", url="http://x/progress/a")
        assert not c.live(25, lambda: c.state == "gone")
    assert len(c.heard) > 12 and len(set(c.heard)) > 10
    c.end("done", url="http://x/result/a", count=12)
    assert c.live(40, lambda: c.state == "gone") and c.kept["last_exit"]


def test_he_leaves_in_a_different_way_each_time():
    ways = []
    for seed in range(12):
        c = Clawd(seed, last_exit=ways[-1] if ways else "").out()
        c.leave()
        assert c.live(20, lambda: c.state == "gone")
        ways.append(c.kept["last_exit"])
    assert all(a != b for a, b in zip(ways, ways[1:])) and len(set(ways)) >= 6


def test_he_can_be_picked_up_and_put_down_elsewhere():
    c = Clawd().out()
    c.grab()
    c.carry(300, 600)
    assert abs(c.middle - 300) < 30
    c.live(0.5)                                     # held still: a drop, not a throw
    c.release(300, 600)
    assert c.live(5, lambda: c.state == "free") and c.ground == 1040 and abs(c.middle - 300) < 40


def test_thrown_he_flies_and_lands_on_the_screen():
    c = Clawd(2).out()
    c.grab()
    c.carry(1700, 300, seconds=0.12)
    c.release(1700, 300)
    assert c.state == "air" and c._thrown
    assert c.live(12, lambda: c.state == "free") and 0 <= c.left <= 1920 - life.WIDE * c.px and c.ground == 1040


def test_shaken_he_gets_dizzy():
    c = Clawd().out()
    c.grab()
    for i in range(16):
        c.carry(900 + (i % 2) * 200, 600, seconds=0.12)
    assert c._dizzy and set(c.heard) & set(LINES["shaken"])


def test_he_stands_on_a_window_rides_with_it_and_falls_when_it_closes():
    c = Clawd().out()
    c.world.windows = [life.Ledge(7, 400, 1000, 500)]
    c.grab()
    c.carry(700, 440)
    c.live(0.4)
    c.release(700, 440)
    assert c.live(4, lambda: c.state == "free") and c.ledge.id == 7 and c.ground == 500
    before = c.middle
    c.actor.stop()
    c.world.windows = [life.Ledge(7, 500, 1100, 560)]
    c.tick(33)
    assert c.ground == 560 and abs(c.middle - before - 100) < 12
    c.world.windows = []
    assert c.live(5, lambda: c.state == "free" and c.ground == 1040) and c.ledge is None


def test_clicking_him_is_fun_and_too_much_of_it_is_not():
    c = Clawd().out()
    done = []
    for _ in range(10):
        c.press(c.middle, c.ground - 10)
        c.tick(33)
        c.release(c.middle, c.ground - 10)
        done.append(c.actor.playing)
        c.live(0.4)
    assert len(set(done)) > 2 and "grumble" in done and done[-1] == "pout"
    assert c.prefs["pokes"] == 10 and not c.pages


def test_two_quick_clicks_while_he_works_open_the_page_and_more_of_them_no_more_pages():
    c = Clawd().out()
    c.work("crawl", run="a", url="http://x/progress/a")
    for n in range(9):
        c.press(c.middle, c.ground - 10)
        c.release(c.middle, c.ground - 10)
        c.live(0.2)
        assert len(c.pages) == (n > 0)
    assert c.pages == ["http://x/progress/a"]


def test_when_a_person_is_needed_he_waits_and_a_click_opens_the_page():
    c = Clawd().out()
    c.work("classify", run="a")
    c.end("review_ready", url="http://x/review-index/a")
    assert not c.live(20, lambda: c.state == "gone")
    c.press(c.middle, c.ground - 10)
    c.release(c.middle, c.ground - 10)
    assert c.pages == ["http://x/review-index/a"]
    assert c.live(30, lambda: c.state == "gone")

    c = Clawd(3).out()                              # nobody comes: he does not stand there all day
    c.end("failed", url="http://x/")
    assert c.live(90, lambda: c.state == "gone") and set(c.heard) & set(LINES["later"])


def test_he_does_not_call_somebody_who_is_already_looking():
    c = Clawd().out()
    c.world.looking = True
    c.end("review_ready", url="http://x/review-index/a")
    assert not c.waiting and c.live(40, lambda: c.state == "gone")


def test_told_to_be_quiet_he_only_says_what_matters():
    c = Clawd(quiet=True).out()
    c.work("crawl", run="a")
    c.live(60)
    assert not c.heard
    c.end("review_ready", url="http://x/")
    c.live(6)
    assert set(c.heard) & set(LINES["review_ready"])


def test_sent_home_he_stays_there_for_that_job():
    c = Clawd().out()
    c.work("crawl", run="a")
    c.do("go")
    assert c.live(20, lambda: c.state == "gone") and c.kept["sent_home"] == "a"
    assert c.dismissed("a") and not c.dismissed("b")
    c = Clawd().out()
    c.do("never")
    assert c.live(20, lambda: c.state == "gone") and c.kept["desktop"] is False


@pytest.mark.parametrize("doing", ["nap", "coffee", "juggle", "uke"])
def test_sent_home_he_drops_what_he_is_doing(doing):
    c = Clawd().out(visit=True)
    c.do(f"snack:{doing}" if doing in life.SNACKS else f"play:{doing}")
    c.live(1)
    assert c.state == "free" and c.actor.busy
    c.do("go")
    assert c.live(4, lambda: c.state in ("out", "gone"))


def test_everything_in_his_menu_works():
    c = Clawd().out(visit=True)
    for command in ("status", "quiet", "quiet", "size:l", "size:s", *(f"snack:{s}" for s in life.SNACKS), *(f"play:{g}" for g in life.GAMES),
                    *(f"hat:{h}" for h in life.CLOTHES), "hat:", *(f"wear:{w}" for w in life.EXTRAS), "wear:", "open"):
        c.do(command)
        assert c.actor.busy or command == "quiet"
        c.live(0.7)
    assert c.kept["hat"] is None and c.kept["wear"] is None and c.kept["size"] == "s"
    assert c.state == "free", "called by hand, he stays"


def test_the_first_time_he_introduces_himself():
    c = Clawd(met=False)
    c.come()
    assert c.live(60, lambda: c.heard and c.heard[-1] == LINES["first"][-1])
    assert [h for h in c.heard if h in LINES["first"]] == LINES["first"] and c.kept["met"]


def test_with_reduced_motion_he_does_not_run_about():
    c = Clawd(still=True)
    c.come()
    c.live(1)
    at = c.left
    c.work("crawl", run="a")
    c.live(40)
    assert c.left == at and c.heard and c.ground == 1040
    c.end("done")
    assert c.live(30, lambda: c.state == "gone")


# --- the app and he -------------------------------------------------------------------------------------
@pytest.fixture
def windows(monkeypatch):
    """As if there were a desktop, with nobody on it yet."""
    monkeypatch.setattr(companion, "possible", lambda: True)
    monkeypatch.setattr(companion, "is_out", lambda: False)


class Him(companion.Companion):
    def __init__(self, sessions):
        self.started = []
        super().__init__("http://localhost:8000/", lambda: sessions, start=self._go)

    def _go(self):
        self.started.append(1)
        return SimpleNamespace(poll=lambda: 0, kill=lambda: None)


def _session(status, **more):
    return SimpleNamespace(session_id="abc", status=SimpleNamespace(value=status), articles=[1, 2, 3], articles_with_content=[1, 2],
                           progress=SimpleNamespace(phase="crawl", detail="Deal - 인수", percent=30), **more)


def test_work_brings_him_out_once_and_he_hears_how_it_went(windows):
    sessions = {}
    him = Him(sessions)
    him.look()
    assert not him.started and not companion.read_feed()

    sessions["abc"] = _session("crawling")
    him.look()
    him.look()
    feed = companion.read_feed()
    assert him.started == [1]
    assert feed["job"]["stage"] == "crawl" and feed["job"]["url"] == "http://localhost:8000/progress/abc"

    sessions["abc"].status.value = "crawl_done"
    him.look()
    feed = companion.read_feed()
    assert feed["job"] is None
    assert (feed["end"]["how"], feed["end"]["count"], feed["end"]["url"]) == ("crawl_done", 3, "http://localhost:8000/review/abc")

    sessions["abc"].status.value = "generating"     # the next part of the same job
    him.look()
    assert him.started == [1, 1] and companion.read_feed()["end"] is None


def test_he_stays_in_when_told_so(windows):
    him = Him({"abc": _session("crawling")})
    prefs.save(desktop=False)
    him.look()
    assert not him.started
    prefs.save(desktop=True, sent_home="abc")
    him._job = None
    him.look()
    assert not him.started
    assert him.call() and him.started == [1]        # called by hand he comes all the same


def test_no_desktop_no_clawd():
    him = Him({"abc": _session("crawling")})        # conftest: not possible here
    him.look()
    assert not him.started


class Stub:
    """Writes down what he was told."""

    def __init__(self):
        self.told, self.state, self.visit = [], "free", False

    def dismissed(self, run):
        return False

    def __getattr__(self, name):
        return lambda *a, **k: self.told.append((name, *a, *([k["how"]] if "how" in k else []), *([k["stage"]] if "stage" in k else [])))


def test_he_follows_the_news_and_obeys():
    now, feed, living = [1000.0], {}, [True]
    him = Stub()
    errand = companion.Errand(him, lambda: now[0], lambda: dict(feed), lambda pid: living[0])
    assert errand.look() and not him.told

    job = {"run": "a", "step": "crawling", "stage": "crawl"}
    feed.update({"from": 1, "job": job})
    errand.look()
    errand.look()
    assert him.told == [("come",), ("work", "crawl")]

    feed.update(job=None, end={"id": "a crawling", "how": "crawl_done", "at": 1001.0})
    errand.look()
    errand.look()
    assert him.told[2:] == [("end", "crawl_done")]

    feed.update(home=1002.0)
    errand.look()
    assert him.told[3:] == [("do", "go")]

    feed.update(job={**job, "run": "b"})
    errand.look()
    living[0] = False                               # the app was killed
    for _ in range(5):
        now[0] += 4
        assert errand.look()
    assert him.told[-1] == ("end", "parent gone")

    feed.update(stop=now[0])
    assert errand.look() is False


def test_news_he_cannot_read_do_not_matter():
    assert companion.read_feed() == {}
    (prefs.folder() / companion.FEED).write_text('{"job": ', encoding="utf-8")
    assert companion.read_feed() == {}
    (prefs.folder() / "clawd.json").write_text('["what?"]', encoding="utf-8")
    assert prefs.load() == prefs.DEFAULTS
    (prefs.folder() / "clawd.json").write_text('{"size": "xxl", "secrets": ["a b", 3, "konami"], "more": 1}', encoding="utf-8")
    assert prefs.load()["size"] == "m" and prefs.load()["secrets"] == ["konami"] and "more" not in prefs.load()


def test_when_the_app_closes_he_goes_first(monkeypatch):
    out = [True, True, True, False]
    monkeypatch.setattr(companion, "is_out", lambda: out.pop(0) if len(out) > 1 else out[0])
    him = Him({})
    him.close()
    assert out == [False] and companion.read_feed()["stop"] > 0


# --- pages ------------------------------------------------------------------------------------------------
@pytest.fixture
def client():
    from app.main import app
    return TestClient(app, raise_server_exceptions=True)


def test_what_he_wears_is_kept_and_shown(client):
    d = client.post("/api/clawd", json={"hat": "santa", "size": "l", "quiet": True}).json()
    assert d["ok"] and (d["hat"], d["size"], d["quiet"], d["desktop"]) == ("santa", "l", True, True)
    page = client.get("/check").text
    assert 'data-clawd-hat="santa"' in page and 'data-clawd-quiet="1"' in page
    assert client.post("/api/clawd", json={"hat": "a hat nobody drew"}).json()["hat"] is None
    assert client.post("/api/clawd", json={"size": "xxl"}).status_code == 422


def test_secrets_are_kept_once_each(client):
    for s in ("konami", "night", "konami"):
        client.post("/api/clawd", json={"secret": s})
    assert prefs.load()["secrets"] == ["konami", "night"]
    assert 'data-clawd-secrets="konami,night"' in client.get("/check").text
    assert client.post("/api/clawd", json={"secret": '"><script>'}).status_code == 422
    assert client.post("/api/clawd", json={"wear": "cape"}).json()["wear"] == "cape"
    assert prefs.load()["secrets"] == ["konami", "night"]


def test_calling_him_where_there_is_no_desktop_says_so(client):
    d = client.post("/api/clawd/call", json={}).json()
    assert d["ok"] is False and "Windows" in d["message"]
    assert client.get("/api/clawd").json()["possible"] is False


def test_calling_him_out_and_sending_him_home(client, windows, monkeypatch):
    him = Him({})
    monkeypatch.setattr(companion, "_companion", him)
    assert client.get("/api/clawd").json()["possible"] is True
    assert client.post("/api/clawd/call", json={}).json()["out"] is True and him.started == [1]
    assert companion.read_feed()["visit"] > 0
    assert client.post("/api/clawd/call", json={"home": True}).json()["out"] is False
    assert companion.read_feed()["home"] > 0


def test_his_scripts_are_loaded_in_order(client):
    page = client.get("/check").text
    at = [page.index(f"/static/js/clawd{n}.js") for n in ("-art", "-acts", "-lines", "-core", "", "-play", "-box", "-eggs")]
    assert at == sorted(at) and at[-1] < page.index("/static/js/app.js")


def test_every_secret_has_a_hint_and_can_be_found():
    eggs = (PAGE_SCRIPTS / "clawd-eggs.js").read_text(encoding="utf-8")
    table = eggs[eggs.index("const SECRETS = {"):eggs.index("const found = new Set")]
    known = re.findall(r"^    (\w+): \['([^']+)', \['(\w+)', '(\w+)'\], '([^']+)', '([^']+)'\]", table, re.M)
    assert len(known) >= 20 and len(known) == table.count("\n    ")
    scripts = "\n".join(p.read_text(encoding="utf-8") for p in PAGE_SCRIPTS.glob("clawd*.js"))
    for key, name, group, drawing, hint, told in known:
        assert drawing in art.art()[group], key
        assert re.search(rf"found\('{key}'\)|'{key}', \(\) =>|streak: '{key}'", scripts), f"{key} can't be found"
    assert max(after for _, after in voice.book()["things"]["finds"].values()) <= len(known)
