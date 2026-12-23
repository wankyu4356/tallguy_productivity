"""Clawd's life on the desktop: strolling, working, chatting, being picked up.

Knows nothing about Windows. Whoever owns him (window.py, or a test) gives him
a World to look at, hands on the mouse, calls tick() some thirty times a
second and shows what view() and `bubble` say.

Places are screen pixels; how high he jumps and how fast he falls is counted
in his own ("art") pixels, so that it looks the same at every size.
"""
from __future__ import annotations

import math
import random
from collections import deque
from datetime import datetime
from typing import Callable, NamedTuple

from app.clawd import art, voice as words
from app.clawd.actor import Actor, acts

GRAVITY, FASTEST = 460.0, 430.0         # art pixels: a second a second, a second
WIDE = art.BODY_W

STAGES = ("start", "network", "login", "crawl", "recommend", "fetch", "classify", "build", "deliver")
GOOD = ("done", "delivered", "trial ok")                      # he celebrates, then goes
CALLS = ("crawl_done", "recommend_done", "review_ready", "held", "failed", "error")   # he waits for a click
BAD = ("failed", "error")
WAIT_FOR_YOU = 45_000                   # how long he waits, in milliseconds

SNACKS = {"coffee": "커피", "donut": "도넛", "fish": "붕어빵", "onigiri": "주먹밥", "apple": "사과",
          "cake": "딸기 케이크", "cone": "아이스크림", "skewer": "떡꼬치", "bun": "호빵",
          "mandarin": "귤", "ramen": "라면", "potato": "군고구마"}
GAMES = {"dance": "춤추기", "sing": "노래하기", "juggle": "저글링", "magic": "마술 보기", "roll": "옆돌기",
         "skate": "스케이트보드", "bubbles": "비눗방울", "hero": "영웅 놀이", "peekaboo": "까꿍 놀이",
         "uke": "우쿨렐레", "nap": "낮잠 자기"}
CLOTHES = {"cap": "야구 모자", "party": "고깔모자", "crown": "왕관", "santa": "산타 모자", "press": "기자 모자",
           "detective": "탐정 모자", "chef": "요리사 모자", "hard": "안전모", "beanie": "털모자",
           "straw": "밀짚모자", "grad": "학사모", "witch": "마녀 모자", "bunny": "토끼 귀", "gat": "갓",
           "flower": "꽃", "ribbon": "리본", "sprout": "새싹", "frog": "개구리 모자", "chick": "병아리",
           "tophat": "신사 모자"}
EXTRAS = {"glasses": "안경", "shades": "선글라스", "moustache": "콧수염", "scarf": "목도리", "bowtie": "나비넥타이",
          "cape": "망토", "medal": "메달"}


class Ledge(NamedTuple):
    """The top edge of a window, where it can be seen."""
    id: int
    left: int
    right: int
    top: int


class World:
    """What he can see of the desktop."""

    def area(self, x: float, y: float) -> tuple[int, int, int, int]:
        """The screen nearest to that point, without the taskbar."""
        return 0, 0, 1920, 1040

    def ledges(self) -> list[Ledge]:
        return []

    def ledge(self, number: int) -> Ledge | None:
        """That window's top edge as it is now; None when it is gone."""
        return next((e for e in self.ledges() if e.id == number), None)

    def cursor(self) -> tuple[int, int]:
        return -9999, -9999

    def watching(self) -> bool:
        """Is the person looking at a page of the app?"""
        return False

    def now(self) -> datetime:
        return datetime.now()


class Bubble(NamedTuple):
    text: str
    start: float
    end: float

    def shown(self, now: float) -> int:
        """How many letters have been said so far."""
        return min(len(self.text), 1 + int((now - self.start) / 28))


class Pet:
    def __init__(self, world: World, prefs: dict, *, px: int = 4, rng: random.Random | None = None,
                 still: bool = False, double_ms: int = 450,
                 remember: Callable[..., None] = lambda **changes: None,
                 open_page: Callable[[str], None] = lambda url: None):
        self.world, self.prefs, self.px = world, prefs, px
        self.rng = rng or random.Random()
        self.remember, self.open_page = remember, open_page
        self.double_ms = double_ms
        self.voice = words.Voice(self.rng)
        self.actor = Actor(self.rng, still)
        self.actor.speak = lambda what, ms: self.say(what, ms=ms)
        self.actor.room = self._room
        self.actor.leave_height = lambda: (self.ground - self._area()[1]) / self.px + art.H
        self.dress(prefs.get("hat"), prefs.get("wear"))

        self.t = 0.0
        self.state = "gone"                 # gone, in, free, held, air, out
        self.base = 0.0                     # screen pixels: where the actor's x = 0 is
        self.ground = 0.0                   # screen pixels: what is under his feet
        self.ledge: Ledge | None = None     # the window he stands on
        self.vx = self.vy = 0.0             # in the air, art pixels a second
        self.bubble: Bubble | None = None
        self.url = ""                       # the page the app has open for this job
        self.visit = False                  # called out by hand: stays when the work is done
        self._again = False                 # called while he was on his way out
        self.job: dict | None = None
        self.waiting: dict | None = None    # something needs the person: a click opens it
        self.offer = ""                     # a page a click opens, without him waiting for it
        self.todo: list[Callable[[], None]] = []

        self._rest = 0.0                    # how long to stand about after the last act
        self._recent: deque[str] = deque(maxlen=7)
        self._chat_at = 2500.0
        self._blink = 0.0
        self._glance = ("open", 0.0)
        self._minute = ""
        self._told: set[str] = set()        # milestones of this job
        self._job_since = 0.0
        self._pressed: dict | None = None
        self._trail: deque[tuple[float, float, float]] = deque(maxlen=24)
        self._turns: deque[float] = deque(maxlen=12)
        self._way = 0
        self._dizzy = False
        self._clicks: deque[float] = deque(maxlen=12)
        self._rub = 0.0
        self._rub_at: tuple[int, int, float] | None = None
        self._petted = -99_999.0
        self._meals: deque[float] = deque(maxlen=6)
        self._tops: list[Ledge] = []
        self._tops_at = -999.0
        self._bounces = 0
        self._thrown = self._leaping = False
        self._spin = 0.0
        self._carry_at = 0.0
        self._ride = 0.0

    # --- where he is -------------------------------------------------------------------
    @property
    def left(self) -> float:
        return self.base + self.actor.x * self.px

    @property
    def middle(self) -> float:
        return self.left + WIDE * self.px / 2

    @property
    def quiet(self) -> bool:
        return bool(self.prefs.get("quiet"))

    @property
    def tall(self) -> float:
        return art.BODY_H * self.px

    def _area(self) -> tuple[int, int, int, int]:
        return self.world.area(self.middle, self.ground - self.tall)

    def _span(self) -> tuple[float, float]:
        """How far to the left and to the right there is something to stand on."""
        left, _, right, _ = self._area()
        if self.ledge:                      # he may stand with one foot in the air
            over = 5 * self.px
            left, right = max(left, self.ledge.left - over), min(right, self.ledge.right + over)
        return left, right

    def _room(self, forward: bool) -> float:
        if self.state == "out":
            return 1e9
        left, right = self._span()
        to_right = forward == (self.actor.facing > 0)
        space = right - self.left - WIDE * self.px if to_right else self.left - left
        return max(0.0, space / self.px)

    def _place(self, x: float, ground: float) -> None:
        self.base, self.ground = x - self.actor.x * self.px, ground

    def resize(self, px: int) -> None:
        middle = self.middle
        self.px = px
        self.base += middle - self.middle

    def view(self) -> tuple[dict, int, int]:
        """The pose for art.frame(), and where its top-left goes on the screen."""
        pose = self.actor.view()
        return (pose, round(self.left) - art.BX * self.px,
                round(self.ground - self.actor.alt * self.px) - (art.BY + art.BODY_H) * self.px)

    def dress(self, hat: str | None, wear: str | None) -> None:
        known = art.art()
        self.actor.base = {"hat": hat if hat in known["hats"] else None,
                           "wear": wear if wear in known["wear"] else None}
        self.actor.pose.update(self.actor.base)

    def refresh(self, prefs: dict) -> None:
        """Something was changed in the settings while he is out."""
        self.prefs.update(prefs)
        if self.quiet:
            self.hush()
        self.dress(self.prefs.get("hat"), self.prefs.get("wear"))
        if not self.prefs.get("desktop", True) and not self.visit:
            self.do("go")

    # --- what the app tells him -----------------------------------------------------------
    def come(self, visit: bool = False, near: float | None = None) -> None:
        """Out onto the desktop, one way or another."""
        if self.state != "gone":
            if visit and not self.visit:
                self.visit = True
                self._again = self.state == "out"
                self.todo = [lambda: self._greet("@hello")]     # and not away again
            return
        self.visit, self._again = visit, False
        x, y = self.world.cursor() if near is None else (near, 0)
        left, top, right, bottom = self.world.area(x, y)
        wide = WIDE * self.px
        # not in the corner where Windows shows its own messages
        spot = near if near is not None else left + (right - left) * self.rng.uniform(0.42, 0.76)
        self.ledge = None
        self.actor.x = self.actor.alt = 0.0
        self._place(max(left + wide, min(right - 3 * wide, spot)), bottom)
        self.actor.pose["flip"] = self.middle > (left + right) / 2 and self.rng.random() < 0.6
        self.state = "in"
        first = not self.prefs.get("met")
        if self.actor.still:
            self.actor.play([{"ms": 1}], "enter")
        else:
            name = "chute" if first else self._way_of("enter", self.prefs.get("last_enter"))
            self.remember(last_enter=name)
            self._face(24)
            self.actor.play(acts()["enter"][name]["steps"], f"enter {name}")
        if first:
            self._introduce()
        elif visit:
            self.todo.append(lambda: self._greet("@hello"))

    def _introduce(self) -> None:
        lines = words.book()["lines"]["first"]
        moves = ("wavebig", "ready", "flip", "purr", "coffee")
        for line, move in zip(lines, moves):
            self.todo.append(lambda line=line, move=move: self._show(line, move, len(line) * 95 + 1300))
        self.prefs["met"] = True
        self.remember(met=True)

    def _show(self, line: str, move: str, ms: float) -> None:
        """An act with these words, instead of its own, for that long."""
        steps = [{k: v for k, v in s.items() if k != "say"} for s in acts()["acts"][move]["steps"]]
        self.actor.play([*steps, {"ms": 200}], move)
        self.say(line, important=True, ms=ms)
        self._rest = max(self._rest, 900.0)

    def _greet(self, key: str) -> None:
        self._play(self.rng.choice(("wave", "wavebig", "bow")))
        greeting = next((k for k in words.topics(self.world.now()) if k.startswith(("on ", "before "))), None)
        hour = next((k for k in words.topics(self.world.now()) if k.startswith("hi ")), None)
        self.say("@" + self.rng.choice([k for k in (key[1:], greeting, hour) if k]))

    def dismissed(self, run: str) -> bool:
        """Was he told to stay away from this job?"""
        return bool(run) and self.prefs.get("sent_home") == run

    def work(self, stage: str, detail: str = "", percent: int = 0, url: str = "", auto: bool = False,
             trial: bool = False, run: str = "", **_) -> None:
        """What is being done right now."""
        if self.dismissed(run):
            return
        before = self.job
        self.url = url or self.url
        self.job = {"run": run, "stage": stage if stage in STAGES else "start", "detail": detail, "percent": percent}
        if before is None:
            if not self._new_here():
                self.todo.clear()           # whatever he was about to do, even to go
            self._told, self._job_since = set(), self.t
            self.waiting, self.offer = None, ""
            key = "@trial start" if trial else "@auto start" if auto else "@at start"
            if not self._new_here():
                self.todo.append(lambda: self._start(key))
        elif before["stage"] != self.job["stage"]:
            self.todo.append(lambda s=self.job["stage"]: self._new_stage(s))
        self._milestones(percent)

    def _new_here(self) -> bool:
        return bool(self.todo) and self.state == "in" and self.actor.playing == "enter chute"

    def _start(self, key: str) -> None:
        self._play("ready")
        self.say(key)

    def _new_stage(self, stage: str) -> None:
        if self.job and self.job["stage"] == stage:
            self._play_for({stage})
            self.say(f"@at {stage}")

    def _milestones(self, percent: int) -> None:
        for at, key in ((25, "quarter"), (50, "half"), (75, "most")):
            if percent >= at and key not in self._told:
                self._told.add(key)
                if percent < at + 12 and self.t - self._job_since > 5000:
                    self.todo.append(lambda key=key: self._cheer_on(key))

    def _cheer_on(self, key: str) -> None:
        self._play(self.rng.choice(("jump", "flip", "wink", "dance")))
        self.say("@" + key)

    def end(self, how: str, url: str = "", count: int = 0, **_) -> None:
        """The work is over: well, badly, or in need of a person."""
        if self.state in ("out", "gone"):
            self.job = None
            return
        self.job = None
        watched = self.world.watching()     # then the page itself says what to do
        self.url = url or self.url
        facts = {"count": count}
        self.todo.clear()
        if self.state == "free" and self.actor.playing not in ("", "ready"):
            self.actor.stop()               # whatever he was at, this is news
        if how in CALLS and not watched:
            self.waiting = {"how": how, "until": self.t + WAIT_FOR_YOU}
            self.todo.append(lambda: self._call(how, facts))
        elif how in GOOD or how in CALLS:
            self.offer = self.url
            self.todo.append(lambda: self._celebrate(how, facts))
            if not self.visit:
                self.todo += [lambda: self._linger(4200), self.leave]
        else:
            self.todo.append(lambda: self._part(how, facts))
            if not self.visit:
                self.todo += [lambda: self._linger(1500), self.leave]

    def _celebrate(self, how: str, facts: dict) -> None:
        self._play_for({"finish"} if self.rng.random() < 0.75 else {"cheer"})
        self.say("@" + how, important=True, ms=5200, **facts)

    def _part(self, how: str, facts: dict) -> None:
        self._play(self.rng.choice(("bow", "wave")))
        self.say(f"@{how}" if how in words.book()["lines"] else "@bye", important=True, **facts)

    def _call(self, how: str, facts: dict) -> None:
        self._play(self.rng.choice(("sad", "cry")) if how in BAD else "call out")
        self.say("@" + how, important=True, ms=6000, **facts)

    def _linger(self, ms: float) -> None:
        self._rest = ms
        self.actor.ended = self.actor.now

    def leave(self, how: str = "") -> None:
        """Away with him: a different way than last time."""
        if self.state in ("out", "gone"):
            return
        self.todo.clear()
        self.waiting = self.job = self._pressed = None
        self.actor.stop()
        self.state = "out"
        self.ledge = None
        if self.actor.still:
            self.say("@bye")
            self.actor.play([{"arms": "wave2", "eyes": "happy", "ms": 1500}, {"hide": True, "ms": 1}], "leave")
            return
        name = how if how in acts()["leave"] else self._way_of("leave", self.prefs.get("last_exit"))
        self.remember(last_exit=name)
        self._face(40)
        self.actor.play(acts()["leave"][name]["steps"], f"leave {name}")

    def _way_of(self, group: str, last: str | None) -> str:
        """One of the ways in or out that fit the day and the room above him."""
        high = (self.ground - self._area()[1]) / self.px > 60
        fits = words.tags(self.world.now()) | ({"high"} if high else set())
        ways = {n: a.get("w", 1) for n, a in acts()[group].items()
                if set(a.get("for", "").split()) <= fits and n != last}
        return self.rng.choices(list(ways), list(ways.values()))[0]

    # --- talking --------------------------------------------------------------------------------
    def facts(self) -> dict:
        now = self.world.now()
        out = {"time": f"{now.hour}시 {now.minute}분" if now.minute else f"{now.hour}시"}
        if self.job:
            detail = self.job["detail"].split(" - ")[-1].strip()
            out["percent"] = self.job["percent"]
            out["section"] = detail if self.job["stage"] == "crawl" else ""
            out["title"] = self.job["detail"].strip() if self.job["stage"] == "fetch" else ""
        return out

    def say(self, what, important: bool = False, ms: float | None = None, **facts) -> None:
        if self.quiet and not important:
            return
        text = self.voice.line(what, **{**self.facts(), **facts})
        if text:
            ms = ms or min(5200, 1500 + 85 * len(text))
            self.bubble = Bubble(text, self.t, self.t + ms)
            self._chat_at = max(self._chat_at, self.bubble.end + self.rng.uniform(2200, 5200))

    def hush(self) -> None:
        self.bubble = None

    def _chat(self) -> None:
        """Something to say, just so."""
        topics = words.topics(self.world.now())
        special = [t for t in topics if t.startswith(("on ", "before ", "lunch", "snack", "off"))]
        if self.waiting:
            key = "nag"
        elif self.job:
            slow = self.t - self._job_since > 12 * 60_000 and "slow" not in self._told
            if slow:
                self._told.add("slow")
            key = "slow" if slow else self._one_of(
                {f"at {self.job['stage']}": 9, "at any": 3, "chat": 3, "trivia": 1, **{t: 1 for t in special}})
        else:
            key = self._one_of({"chat": 9, "trivia": 3, "rare": 0.4,
                                **{t: 1 for t in topics}, **{t: 3 for t in special}})
        self.say("@" + key)

    def _one_of(self, weights: dict[str, float]) -> str:
        return self.rng.choices(list(weights), list(weights.values()))[0]

    # --- a moment of his life ----------------------------------------------------------------------
    def tick(self, ms: float) -> None:
        ms = min(ms, 120.0)                 # after a hiccup of the computer he goes on, not ahead
        self.t += ms
        if self.state == "gone":
            return
        if self.state == "held":
            self._hang()
        elif self.state == "air":
            self._fall(ms)
        elif self.state == "free":
            self._stand()
        if self._pressed and self.state == "free":
            self._squeeze()
        self.actor.tick(ms)
        if not self.actor.busy:
            if self.state == "out":
                self.state, self.bubble = "gone", None
                if self.job or self._again:     # something new came up on his way out
                    self.come(self._again)
                    if self.job:
                        self.todo.append(lambda: self._start("@at start"))
                return
            if self.state == "in":
                self.state = "free"
                self._rest = 250.0
        if self.state == "free" and not self.actor.busy and not self._pressed:
            self._live()
        if self.bubble and self.t >= self.bubble.end:
            self.bubble = None
        if self.state == "free" and not self.bubble and self.t >= self._chat_at and not self.actor.busy:
            self._chat()
            self._chat_at = max(self._chat_at, self.t + 4000)
        self._look_at_clock()

    def _look_at_clock(self) -> None:
        now = self.world.now()
        minute = f"{now:%H:%M}"
        if minute != self._minute:
            self._minute = minute
            key = words.right_now(now)
            if key and self.state == "free" and not self.waiting:
                self.todo.insert(0, lambda: (self._play("cheer"), self.say("@" + key)))

    def _live(self) -> None:
        rested = self.actor.now - self.actor.ended >= self._rest
        if self.todo:
            if rested or self._rest < 600:
                self._rest = 250.0
                self.todo.pop(0)()
        elif rested:
            self._next()
        else:
            self._idle()

    def _idle(self) -> None:
        """Standing about: he blinks, and watches the mouse when it is near."""
        pose, now = self.actor.pose, self.t
        if now >= self._blink:
            self._blink = now + self.rng.uniform(1800, 4600)
        if self._blink - now > 1700 and now - (self._blink - 4600) < 130:
            pose["eyes"] = "blink"
            return
        x, y = self.world.cursor()
        dx, dy = x - self.middle, y - (self.ground - self.tall / 2)
        if math.hypot(dx, dy) < 75 * self.px:
            if abs(dx) > 11 * self.px and abs(dx) > abs(dy) * 0.6:
                eyes = "right" if (dx > 0) == (self.actor.facing > 0) else "left"
            else:
                eyes = "up" if dy < -7 * self.px else "open"
        else:
            if now >= self._glance[1]:
                self._glance = (self.rng.choice(("open", "open", "open", "left", "right", "up")),
                                now + self.rng.uniform(700, 2200))
            eyes = self._glance[0]
        pose["eyes"] = eyes

    def _next(self) -> None:
        """Nothing to do: think of something."""
        dice = self.rng.random()
        if self.waiting:
            if self.world.watching():       # they have come by themselves
                self._opened()
                return
            if self.t > self.waiting["until"]:
                self.waiting = None
                self.say("@later", important=True)
                self._play("bow")
                if not self.visit:
                    self.todo += [lambda: self._linger(1800), self.leave]
                return
            self._play_for({"wait"})
            if not self.bubble and dice < 0.7:
                self.say("@nag", important=dice < 0.3)
            self._rest = self.rng.uniform(300, 1500)
        elif self.job:
            if dice < 0.60:
                self._play_for({self.job["stage"]})
            elif dice < 0.80:
                self._stroll()
            else:
                self._play_for({"idle"} | words.tags(self.world.now()))
            self._rest = self.rng.uniform(250, 1400)
        else:
            if dice < 0.30:
                self._stroll()
            elif dice < 0.36:
                self._visit_cursor()
            else:
                self._play_for({"idle", "break"} | words.tags(self.world.now()))
            self._rest = self.rng.uniform(700, 3400)

    # --- doing things -----------------------------------------------------------------------------------
    def _play_for(self, fits: set[str]) -> None:
        """One of the acts for that, not one of the last few."""
        holidays = {"christmas", "seollal", "chuseok", "halloween"} & fits
        pool = {n: a.get("w", 1) * (4 if holidays & set(a["for"].split()) else 1)
                for n, a in acts()["acts"].items()
                if fits & set(a.get("for", "").split())}
        fresh = {n: w for n, w in pool.items() if n not in self._recent} or pool
        if fresh:
            self._play(self.rng.choices(list(fresh), list(fresh.values()))[0])

    def _play(self, name: str, given: str | None = None) -> None:
        steps = acts()["acts"][name]["steps"]
        needs = _reach(name)
        self._face(needs[1])
        self._recent.append(name)
        self.actor.given = given
        self.actor.play(steps, name)

    def _face(self, ahead: float) -> None:
        """Turned so that there is room in front of him."""
        state, self.state = self.state, "free"
        if self._room(True) < ahead and self._room(False) > self._room(True):
            self.actor.pose["flip"] = not self.actor.pose["flip"]
        self.state = state

    def _stroll(self) -> None:
        """Somewhere else, on foot. Now and then up onto a window, or down."""
        if self.rng.random() < 0.16 and self._leap():
            return
        ahead, behind = self._room(True), self._room(False)
        turn = ahead < 8 or (behind > 12 and self.rng.random() < 0.35)
        far = min(self.rng.uniform(10, 52), (behind if turn else ahead) - 1)
        if self.ledge and self.rng.random() < 0.22:
            self._jump_down()
            return
        if far < 4:
            self._play("look about")
            return
        steps: list[dict] = [{"turn": True, "ms": 120}] if turn else []
        dice = self.rng.random()
        if dice < 0.68:
            steps += [{"walk": far}]
        elif dice < 0.85:
            steps += [{"run": far}, {"legs": "stand", "slide": min(3, far / 4), "puff": ["dust", 15, 7], "ms": 160}]
        else:
            hops = max(1, int(far / 6))
            steps += [{"eyes": "happy", "rep": hops, "do": [{"hop": 4, "dx": far / hops}, {"ms": 60}]}]
        self.actor.play(steps, "stroll")

    def _jump_down(self) -> None:
        edge_right = self.rng.random() < 0.5
        ahead_is_right = self.actor.facing > 0
        steps: list[dict] = [] if edge_right == ahead_is_right else [{"turn": True, "ms": 120}]
        far = max(0.0, self._room(edge_right == ahead_is_right) - 1)
        self.actor.play([*steps, {"walk": min(far, 60)}, {"eyes": "down", "lean": 1, "ms": 700},
                         {"sq": 1, "eyes": "squint", "ms": 200}], "to the edge")

        def off() -> None:
            self.ledge = None
            self._fly(self.actor.facing * 42, -70)
        self.todo.insert(0, off)

    def _leap(self) -> bool:
        """Up onto a window that is within reach."""
        if self.actor.still:
            return False
        _, top, _, _ = self._area()
        near = []
        for e in self.world.ledges():
            up = (self.ground - e.top) / self.px
            inside = min(max(self.middle, e.left + 14 * self.px), e.right - 14 * self.px)
            if (18 < up < 105 and e.right - e.left > 40 * self.px and e.top - top > 16 * self.px
                    and abs(inside - self.middle) / self.px < 60):
                near.append((e, inside))
        if not near:
            return False
        e, x = self.rng.choice(near)
        up = (self.ground - e.top) / self.px + 9
        vy = -math.sqrt(2 * GRAVITY * up)
        seconds = -vy / GRAVITY + math.sqrt(2 * 9 / GRAVITY)
        vx = (x - self.middle) / self.px / seconds
        self.actor.pose["flip"] = vx < 0
        self.actor.play(acts()["acts"]["get ready"]["steps"], "get ready")

        def jump() -> None:
            self.ledge = None
            self._leaping = True
            self._fly(vx, vy)
        self.todo.insert(0, jump)
        return True

    def _visit_cursor(self) -> None:
        """Runs up to a mouse that lies still nearby, and is proud of it."""
        x, y = self.world.cursor()
        far = (x - self.middle) / self.px
        if not (self.ground - 30 * self.px < y < self.ground and 24 < abs(far) < 130):
            self._stroll()
            return
        ahead = (far > 0) == (self.actor.facing > 0)
        go = min(abs(far) - 15, self._room(ahead))
        self.actor.play([*([] if ahead else [{"turn": True, "ms": 120}]), {"eyes": "wide", "sign": "bang", "ms": 400},
                         {"run": go}, {"arms": "point", "eyes": "happy", "say": "@cursor", "hop": 5}, {"ms": 900}], "cursor")

    # --- standing, and what he stands on -------------------------------------------------------------------
    def _stand(self) -> None:
        if self.ledge:
            now = self.world.ledge(self.ledge.id)
            if now is None:
                self._floor_gone()
                return
            before, self.ledge = self.ledge, now
            same = (now.right - now.left) == (before.right - before.left)
            dx, dy = now.left - before.left if same else 0, now.top - before.top
            self.base += dx
            self.ground = now.top
            self._ride += abs(dx) + abs(dy)
            if self._ride > 60 and (dx or dy):
                self._ride = -4000.0
                self.say("@ledge ride")
            self._ride = max(self._ride - 1, -4000.0) if self._ride > 0 else min(0.0, self._ride + 8)
            if not now.left - 4 * self.px < self.middle < now.right + 4 * self.px:
                self._floor_gone()
            return
        left, _, right, bottom = self._area()
        if self.actor.alt == 0 and bottom - self.ground > 2 * self.px:
            self._fly(0, 0)                 # the taskbar went away under him
        else:
            self.ground = bottom
        wide = WIDE * self.px
        if self.left < left - wide / 2 or self.left > right - wide / 2:
            self._place(max(left, min(right - wide, self.left)), self.ground)

    def _floor_gone(self) -> None:
        self.ledge = None
        self.say("@ledge gone")
        self._fly(0, -40)

    # --- in the air ---------------------------------------------------------------------------------------------
    def _fly(self, vx: float, vy: float) -> None:
        """Off his feet, with that speed (art pixels a second)."""
        self.actor.stop()
        self.ground -= self.actor.alt * self.px
        self.actor.alt = 0.0
        self.vx, self.vy = vx, vy
        self.state = "air"
        self._spin, self._bounces, self._tops_at = 0.0, 0, -999.0
        if self.actor.still:                # no flight: straight to where it would end
            self._tops = self.world.ledges()
            self._settle(self._below(self.ground - 1, 1e9))

    def _tops_now(self) -> list[Ledge]:
        if self.t - self._tops_at > 250:
            self._tops, self._tops_at = self.world.ledges(), self.t
        return self._tops

    def _below(self, y0: float, y1: float) -> Ledge | None:
        """The first window he meets on the way down, or None for the floor."""
        margin = 3 * self.px
        met = [e for e in self._tops if y0 <= e.top <= y1
               and e.left - margin < self.middle < e.right + margin
               and e.top - self._area()[1] > 12 * self.px]
        return min(met, key=lambda e: e.top) if met else None

    def _fall(self, ms: float) -> None:
        s = ms / 1000
        self.vy = min(FASTEST, self.vy + GRAVITY * s)
        before = self.ground
        self.base += self.vx * self.px * s
        self.ground += self.vy * self.px * s
        self._tops_now()

        left, _, right, bottom = self._area()
        wide = WIDE * self.px
        if (self.left < left and self.vx < 0) or (self.left + wide > right and self.vx > 0):
            hit = abs(self.vx)
            self._place(max(left, min(right - wide, self.left)), self.ground)
            self.vx *= -0.55
            if hit > 90:
                self.actor.puff("ring", 13 if self.vx < 0 else -4, 1)
                self.say("@wall")

        fast = abs(self.vx) > 130 or self._spin
        if fast:
            self._spin += self.vx * s / 9
        self.actor.pose.update(
            arms="high", legs="tuck", mouth="o" if self.vy > 260 else None, sq=0,
            eyes="dizzy" if self._dizzy else "squint" if self.vy > 330 else "wide" if self.vy > 40 or self._thrown else "happy",
            rot=int(self._spin) % 4 if fast and self.vy < 300 else 0, lean=0)

        met = self._below(before, self.ground) if self.vy > 0 else None
        if met or self.ground >= bottom:
            floor = met.top if met else bottom
            if self.vy > 210 and self._bounces < 2 and self._thrown:
                self.ground = floor
                self._bounces += 1
                self.actor.puff("dust", -4, 7)
                self.actor.puff("dust", 18, 7)
                self.vy, self.vx = -self.vy * 0.42, self.vx * 0.6
            else:
                self._settle(met)

    def _settle(self, ledge: Ledge | None) -> None:
        """Back on his feet."""
        speed, self.ledge = self.vy, ledge
        self.ground = ledge.top if ledge else self._area()[3]
        self.state = "free"
        self.vx = self.vy = 0.0
        self.actor.pose.update(rot=0, mouth=None)
        leaping, thrown, dizzy = self._leaping, self._thrown, self._dizzy
        self._leaping = self._thrown = self._dizzy = False
        self._ride = 0.0
        self._rest = 500.0
        if self.actor.still:
            self.actor.reset()
        elif dizzy:
            self._play(self.rng.choice(("dizzy", "dizzyfall")))
            self.say("@dizzy")
            return
        elif speed > 400 and not leaping:
            self._play("splat" if thrown or speed >= FASTEST else "landhard")
            self.say("@land hard")
            return
        elif speed > 330 and not leaping:
            self._play("landhard")
            self.say("@land hard")
            return
        else:
            self._play("land" if speed > 120 else "landsoft")
        if ledge and (leaping or self.rng.random() < 0.7):
            self.say("@ledge")
        elif not leaping and not self.bubble and self.rng.random() < 0.6:
            self.say("@drop")

    # --- hands on him -----------------------------------------------------------------------------------------------
    def press(self, x: float, y: float) -> None:
        if self.state in ("gone", "in", "out"):
            self._pressed = None
            if self.offer and self.state == "out":
                self._open(self.offer)
            return
        self._pressed = {"t": self.t, "x": x, "y": y}
        self._trail.clear()
        self._trail.append((self.t, x, y))
        if self.state == "air":             # caught
            self._take()
        else:
            self.actor.stop()

    def drag(self, x: float, y: float) -> None:
        if not self._pressed:
            return
        t0, x0, _ = self._trail[-1] if self._trail else (self.t, x, y)
        self._trail.append((self.t, x, y))
        if self.state != "held":
            if math.hypot(x - self._pressed["x"], y - self._pressed["y"]) < max(4, 1.5 * self.px):
                return
            self._take()
        dx, dt = x - x0, max(1.0, self.t - t0)
        way = (dx > 0) - (dx < 0)
        if way and abs(dx) / dt * 1000 > 90 * self.px:
            if self._way and way != self._way:
                self._turns.append(self.t)
            self._way = way

    def _take(self) -> None:
        self.state = "held"
        self.ledge = None
        self.actor.stop()
        self.ground -= self.actor.alt * self.px
        self.actor.alt = 0.0
        self._turns.clear()
        self._way = 0
        self._dizzy = False
        self._pressed["since"] = self.t
        self._pressed["from"] = (self.left, self.ground)
        self._carry_at = self.t + self.rng.uniform(1800, 3200)
        self.say("@grab")

    def _hang(self) -> None:
        """From the hand that holds him, feet dangling."""
        since = self.t - self._pressed["since"]
        _, x, y = self._trail[-1]
        to_x, to_y = x - WIDE * self.px / 2, y + (art.BODY_H + 0.5) * self.px
        k = min(1.0, since / 140)
        x0, y0 = self._pressed["from"]
        self._place(x0 + (to_x - x0) * k, y0 + (to_y - y0) * k)

        vx, _ = self._speed()
        swing = max(-2, min(2, round(vx / 70))) * self.actor.facing
        if len([t for t in self._turns if self.t - t < 1300]) >= 5 and not self._dizzy:
            self._dizzy = True
            self._turns.clear()
            self.say("@shaken")
        still = self.actor.still
        self.actor.pose.update(
            arms="high", lean=0 if still else swing, sq=-1 if since < 260 and not still else 0, mouth=None, rot=0,
            legs="tuck" if still else ("swingA", "stand", "swingB", "stand")[int(self.t / 170) % 4],
            eyes="dizzy" if self._dizzy else "wide" if since < 700 else "happy" if abs(vx) > 60 else "down")
        if self.t > self._carry_at and not self.bubble:
            self._carry_at = self.t + self.rng.uniform(3500, 6500)
            self.say("@carry")

    def _speed(self) -> tuple[float, float]:
        """Of the hand, over the last moment, in art pixels a second."""
        late = [p for p in self._trail if self.t - p[0] <= 110]
        if len(late) < 2 or late[-1][0] == late[0][0]:
            return 0.0, 0.0
        s = (late[-1][0] - late[0][0]) / 1000 * self.px
        return (late[-1][1] - late[0][1]) / s, (late[-1][2] - late[0][2]) / s

    def _squeeze(self) -> None:
        """Pressed and held: flatter and flatter."""
        held = self.t - self._pressed["t"]
        level = sum(held > at for at in (330, 620, 950, 1350))
        if level > self._pressed.get("level", 0):
            self._pressed["level"] = level
            if level == 2:
                self.say("@press")
        self.actor.pose.update(sq=1 if not level else 1 + level, eyes="open" if not level else "squint",
                               arms="down" if not level else "out", legs="stand")

    def release(self, x: float, y: float) -> None:
        pressed, self._pressed = self._pressed, None
        if not pressed or self.state in ("gone", "in", "out"):
            return
        if self.state == "held":
            vx, vy = self._speed()
            vx, vy = max(-420.0, min(420.0, vx)), max(-420.0, min(420.0, vy))
            self._thrown = math.hypot(vx, vy) > 150
            if not self._thrown:
                vx, vy = vx * 0.4, max(0.0, vy * 0.4)
            high = (self._area()[3] - self.ground) / self.px
            if self._thrown:
                self.say("@thrown")
            elif high > 90:
                self.say("@drop high")
            dizzy = self._dizzy
            self._fly(vx, vy)
            self._dizzy = dizzy
            return
        self.actor.reset()
        level = pressed.get("level", 0)
        if level:
            self.say("@big jump")
            self.ledge = None
            self._leaping = True            # comes down on his feet
            self._fly(self.rng.uniform(-14, 14), -(120 + 55 * level))
        else:
            self._click()

    def _click(self) -> None:
        now = self.t
        double = bool(self._clicks) and now - self._clicks[-1] < self.double_ms
        self._clicks.append(now)
        self.prefs["pokes"] = self.prefs.get("pokes", 0) + 1
        if self.waiting or self.offer:
            self._open(self.url)
            self._opened()
            return
        if double and self.url:
            self._open(self.url)
            return
        lately = len([t for t in self._clicks if now - t < 5000])
        if self.prefs["pokes"] == 100:
            self._play("finished")
            self.say("@poke hundred")
        elif lately >= 10:
            self._clicks.clear()
            self._play("pout")
        elif lately in (6, 7):
            self._play("grumble")
            self.say("@poke much")
        else:
            self._play_for({"poke"})
            if self.actor.playing != "tickle":
                self.say("@status" if self.job and self.job["percent"] and self.rng.random() < 0.35 else "@poke")
        self._rest = 500.0

    def _opened(self) -> None:
        """The page he was waiting with is being looked at."""
        self.waiting, self.offer = None, ""
        self.todo.clear()
        if not self.visit:
            self.todo += [lambda: self._linger(1400), self.leave]
        if not self.actor.busy:
            self._play(self.rng.choice(("wavebig", "jump", "wink")))

    def _open(self, url: str) -> None:
        self.say("@opening", important=True)
        self._play("wave")
        self.open_page(url)

    def hover(self, x: float, y: float) -> None:
        """The mouse moves over him, no button down: stroking."""
        if self.state != "free" or self._pressed:
            self._rub_at = None
            return
        if self._rub_at and self.t - self._rub_at[2] < 400:
            self._rub = max(0.0, self._rub - (self.t - self._rub_at[2]) * 0.03 * self.px) + abs(x - self._rub_at[0])
        else:
            self._rub = 0.0
        self._rub_at = (x, y, self.t)
        if self._rub > 3.4 * WIDE * self.px and self.t - self._petted > 5000 and self.actor.playing not in ("pout",):
            self._petted, self._rub = self.t, 0.0
            self._play_for({"pet", "love"})
            self.say("@pet")

    # --- from his menu -------------------------------------------------------------------------------------------------
    def do(self, command: str) -> None:
        what, _, which = command.partition(":")
        if self.state in ("gone", "out"):
            return
        if what == "go":
            if self.job:
                self.prefs["sent_home"] = self.job["run"]
                self.remember(sent_home=self.job["run"])
            self.visit = False
            self.say("@go away", important=True)
            self.todo.clear()
            self.todo += [lambda: self._linger(900), self.leave]
            self.waiting = self.job = None
        elif what == "never":
            self.prefs["desktop"] = self.visit = False
            self.remember(desktop=False)
            self.say("@never", important=True, ms=4200)
            self.todo.clear()
            self.todo += [lambda: self._linger(3300), self.leave]
            self.waiting = self.job = None
        elif what == "open":
            self._open(self.url)
        elif what == "status":
            self._play("think" if self.job else "wink")
            self.actor.stop() if self.actor.still else None
            self.say("@status" if self.job and self.job["percent"] else
                     f"@at {self.job['stage']}" if self.job else "@status idle", important=True)
        elif what == "quiet":
            self.prefs["quiet"] = not self.quiet
            self.remember(quiet=self.prefs["quiet"])
            self.say("@quiet" if self.quiet else "@talk again", important=True)
        elif what == "snack":
            self._feed(which)
        elif what == "play":
            self._play(which if which in acts()["acts"] else self.rng.choice(list(GAMES)))
        elif what == "size":
            bigger = "sml".index(which) > "sml".index(self.prefs.get("size", "m"))
            self.prefs["size"] = which
            self.remember(size=which)
            self._play("jump")
            self.say("@bigger" if bigger else "@smaller")
        elif what in ("hat", "wear"):
            self.prefs[what] = which or None
            self.remember(**{what: which or None})
            self.dress(self.prefs.get("hat"), self.prefs.get("wear"))
            self.actor.stop()
            self.actor.puff("poof", -1, -8)
            self._play("wink" if which else "stretch")
            self.say("@dress" if which else "@undress")

    def _feed(self, food: str) -> None:
        food = food if food in SNACKS else self.rng.choice(list(SNACKS))
        self._meals.append(self.t)
        full = len([t for t in self._meals if self.t - t < 180_000]) >= 5
        self._play("stuffed" if full else "eat", given=food)
        if not full and self.rng.random() < 0.7:
            # what he thinks of it, once it is gone
            self.todo.insert(0, lambda: self.say(f"@eat {food}"))


def _reach(name: str) -> tuple[float, float]:
    """How far to the left and right of him an act needs room, in art pixels."""
    if name not in _reached:
        low = high = 0.0

        def look(steps: list) -> None:
            nonlocal low, high
            for s in steps:
                for part in (s.get("do"), *(s.get("any") or [])):
                    if part:
                        look(part)
                for key in ("items", "add", "under"):
                    for thing, x, _ in s.get(key, {}).values():
                        low = max(low, -x)
                        high = max(high, x + len(art.frames_of(art.sprite(thing))[0][0]) - WIDE)
                far = s.get("walk") or s.get("run") or s.get("slide") or s.get("dx") or 0
                high = max(high, far)
        look(acts()["acts"][name]["steps"])
        _reached[name] = (low, high)
    return _reached[name]


_reached: dict[str, tuple[float, float]] = {}
