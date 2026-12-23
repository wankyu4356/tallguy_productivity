"""How Clawd moves: he plays the acts written in static/js/clawd-acts.js.

An act is a list of steps. A step changes his pose (any key of art.NEUTRAL),
lasts `ms` milliseconds (or a random time between two), and may also:

    say    something: "@key" picks a line from clawd-lines.js
    walk run slide   go that many art pixels forward (backward when negative)
    hop    jump that high, `dx` far
    rise   go up, `far` forward: a height, "out" (leaves the screen) or "floor";
           `alt` puts him at a height at once
    off    move to [x, y] within the scene, in an `arc`, with a `gait`
    items  what is around him: {id: [drawing, x, y]}; `add`, `under` (behind the
           others), `drop` "id id", `move` {id: [x, y, arc]}
    sign   something over his head while the step lasts, or [name, ms]
    puff   a drawing that plays once: [name, x, y] or a list of them
    burst  that many bits of confetti;  fall  [drawing, how many] drift down
    shake  tremble that far;  turn  face the other way
    rep    do the steps in `do` that many times;  any  one of these lists

Every act starts and ends in his neutral pose. Nothing here knows about
Windows or time: whoever owns him calls tick() with the time that went by.
static/js/clawd.js plays the same steps on the pages.
"""
from __future__ import annotations

import random
from typing import Callable, Generator, Iterator

from app.clawd import art

WALK, RUN = 13.0, 34.0              # art pixels a second
GAIT = {"walk": (130, ("walkA", "walkB")), "run": (85, ("runA", "runB")),
        "swing": (260, ("swingA", "swingB"))}
OVERHEAD = (9, -3)                  # the bottom middle of a sign
MS = 160

Steps = list[dict]
Script = Generator[None, None, None]


def acts() -> dict:
    return art.shared("clawd-acts.js")


class Actor:
    """One Clawd: his pose, what is around him, and the act he is playing."""

    def __init__(self, rng: random.Random | None = None, still: bool = False):
        self.rng = rng or random.Random()
        self.still = still                  # reduced motion: poses, no movement
        self.now = 0.0                      # milliseconds
        self.x = self.alt = 0.0             # art pixels: along the floor, above it
        self.pose = dict(art.NEUTRAL)
        self.base = {"hat": None, "wear": None}     # what he wears between acts
        self.items: dict[str, list] = {}
        self.puffs: list[dict] = []
        self.bits: list[dict] = []          # confetti, snow, petals: whatever falls by itself
        self.sign: tuple[str, float] | None = None
        self.shake = 0
        self.script: Script | None = None
        self.playing = ""
        self.given: str | None = None       # what "$" stands for in an act
        self.ended = 0.0
        # Set by the owner. room(forward) says how far he can go that way.
        self.speak: Callable[[object, float | None], None] = lambda what, ms: None
        self.room: Callable[[bool], float] = lambda forward: 1e9
        self.leave_height: Callable[[], float] = lambda: 400.0

    # --- playing ---------------------------------------------------------------
    @property
    def busy(self) -> bool:
        return self.script is not None

    @property
    def facing(self) -> int:
        return -1 if self.pose["flip"] else 1

    def play(self, steps: Steps | Script, name: str = "") -> None:
        """Start an act; whatever he was doing ends here and now."""
        self.stop()
        self.playing = name
        self.script = self.perform(steps) if isinstance(steps, list) else steps

    def stop(self) -> None:
        if self.script is not None:
            self.script.close()
            self.script = None
            self.playing = ""
            self.ended = self.now
        self.clear_up()
        self.reset()

    def clear_up(self) -> None:
        """What still stands around him goes up in little clouds."""
        for name, x, y, _ in self.items.values():
            rows = art.frames_of(art.sprite(name))[0]
            w, h = len(rows[0]), len(rows)
            if w * h >= 24:
                kind = "poof" if w * h >= 120 else "poofS"
                cloud = art.frames_of(art.sprite(kind))[0]
                self.puff(kind, x + (w - len(cloud[0])) / 2, y + (h - len(cloud)) / 2)
        self.items = {}

    def reset(self) -> None:
        flip, beat = self.pose["flip"], self.pose.get("beat", 0)
        self.pose = {**art.NEUTRAL, **self.base, "flip": flip, "beat": beat}
        self.items = {}
        self.sign = None
        self.shake = 0

    def tick(self, ms: float) -> None:
        self.now += ms
        self.pose["beat"] = int(self.now / 160)
        if self.script is not None:
            try:
                next(self.script)
            except StopIteration:
                hidden = self.pose["hide"]
                self.script, self.playing, self.ended = None, "", self.now
                self.clear_up()
                self.reset()
                self.pose["hide"] = hidden          # gone is gone, until he is called
        self.puffs = [p for p in self.puffs if self._puff_frame(p) is not None]
        self._drift(ms)
        if self.sign and self.now >= self.sign[1]:
            self.sign = None

    # --- the steps ----------------------------------------------------------------
    def perform(self, steps: Steps) -> Script:
        for s in steps:
            if "rep" in s:
                for _ in range(self._count(s["rep"])):
                    yield from self.perform(s["do"])
            elif "any" in s:
                yield from self.perform(self.rng.choice(s["any"]))
            else:
                yield from self._step(s)

    def _count(self, n) -> int:
        return self.rng.randint(*n) if isinstance(n, list) else n

    def _ms(self, v) -> float:
        return self.rng.uniform(*v) if isinstance(v, list) else float(v)

    def _step(self, s: dict) -> Script:
        for key, v in s.items():
            if key in art.NEUTRAL and key != "items":
                self.pose[key] = self.given if v == "$" else v
        if s.get("turn"):
            self.pose["flip"] = not self.pose["flip"]
        if "items" in s:
            self.items = {}
        for name in s.get("drop", "").split():      # first what goes, then what comes
            self.items.pop(name, None)
        for key, front in (("items", True), ("add", True), ("under", False)):
            come = {k: [v[0], float(v[1]), float(v[2]), self.now] for k, v in s.get(key, {}).items()}
            self.items = {**self.items, **come} if front else {**come, **self.items}
        if "say" in s:
            self.speak(s["say"], s.get("hold"))
        if "puff" in s:
            for p in (s["puff"] if isinstance(s["puff"][0], list) else [s["puff"]]):
                self.puff(*p)
        if "burst" in s and not self.still:
            self.burst(s["burst"])
        if "fall" in s and not self.still:
            self.fall(*s["fall"])
        if "alt" in s:
            self.alt = self.leave_height() if s["alt"] == "out" else float(s["alt"])
        if self.still:
            self.alt = 0.0
            self.shake = 0
            if "sign" in s:
                self.show(s["sign"], 900)
            yield from self._wait(max(self._ms(s.get("ms", MS)), 700) if self._telling(s) else 0)
            return

        moves, ms = self._moves(s)
        if "sign" in s:
            self.show(s["sign"], ms)
        self.shake = s.get("shake", 0)
        start = self.now
        while True:
            t = min(1.0, (self.now - start) / ms) if ms > 0 else 1.0
            for move in moves:
                move(t, self.now - start)
            if t >= 1:
                break
            yield
        self.shake = 0
        if s.get("gait") or "walk" in s or "run" in s:
            self.pose["legs"] = "stand"

    def _telling(self, s: dict) -> bool:
        """Worth holding still for: a step that shows or says something."""
        return any(k in s for k in ("prop", "say", "items", "add", "eyes", "sign", "hat"))

    def _wait(self, ms: float) -> Script:
        end = self.now + ms
        while self.now < end:
            yield

    def _moves(self, s: dict) -> tuple[list[Callable[[float, float], None]], float]:
        """What changes little by little during a step, and how long it takes."""
        moves: list[Callable[[float, float], None]] = []
        ms = self._ms(s["ms"]) if "ms" in s else None
        for gait, speed in (("walk", WALK), ("run", RUN), ("slide", RUN)):
            if gait in s:
                dist = self._fit(s[gait])
                ms = ms if ms is not None else abs(dist) / speed * 1000
                moves.append(self._along(dist))
                if gait != "slide":
                    moves.append(self._stepping(gait))
        if s.get("gait"):
            moves.append(self._stepping(s["gait"]))
        if "hop" in s:
            height = s["hop"]
            ms = ms if ms is not None else 150 + height * 16
            moves.append(self._along(self._fit(s.get("dx", 0))))
            moves.append(self._jumping(height, "legs" in s))
        if "rise" in s:
            out = s["rise"] == "out"
            height = (self.leave_height() if out else -self.alt if s["rise"] == "floor" else float(s["rise"]))
            ms = ms if ms is not None else 700
            moves.append(self._rising(height, s.get("ease", "in" if out else "")))
            if s.get("far"):
                moves.append(self._along(float(s["far"]) if out else self._fit(s["far"])))
        if "off" in s:
            moves.append(self._offset(s["off"], s.get("arc", 0)))
        for name, to in s.get("move", {}).items():
            if name in self.items:
                moves.append(self._carry(name, to))
        for key in ("kx", "ky", "gone", "wipe"):
            if f"to_{key}" in s:
                moves.append(self._towards(key, s[f"to_{key}"]))
        return moves, MS if ms is None else ms

    def _fit(self, dist: float) -> float:
        """No further than there is room."""
        limit = max(0.0, self.room((dist > 0) == (self.facing > 0)))
        return max(-limit, min(limit, float(dist)))

    def _along(self, dist: float):
        x0, way = self.x, self.facing

        def move(t: float, _: float) -> None:
            self.x = x0 + way * dist * t
        return move

    def _stepping(self, gait: str):
        every, legs = GAIT[gait]

        def move(_: float, passed: float) -> None:
            self.pose["legs"] = legs[int(passed / every) % 2]
        return move

    def _jumping(self, height: float, own_legs: bool):
        y0 = self.alt

        def move(t: float, _: float) -> None:
            self.alt = y0 + height * 4 * t * (1 - t)
            if not own_legs:
                self.pose["legs"] = "tuck" if 0 < t < 1 else "stand"
        return move

    def _rising(self, height: float, ease: str):
        y0 = self.alt

        def move(t: float, _: float) -> None:
            k = t * t if ease == "in" else 1 - (1 - t) * (1 - t) if ease == "out" else t
            self.alt = y0 + height * k
        return move

    def _offset(self, to: list, arc: float):
        x0, y0 = self.pose["ox"], self.pose["oy"]

        def move(t: float, _: float) -> None:
            self.pose["ox"] = x0 + (to[0] - x0) * t
            self.pose["oy"] = y0 + (to[1] - y0) * t - arc * 4 * t * (1 - t)
        return move

    def _carry(self, name: str, to: list):
        item = self.items[name]
        x0, y0, arc = item[1], item[2], to[2] if len(to) > 2 else 0

        def move(t: float, _: float) -> None:
            item[1] = x0 + (to[0] - x0) * t
            item[2] = y0 + (to[1] - y0) * t - arc * 4 * t * (1 - t)
        return move

    def _towards(self, key: str, to: float):
        v0 = self.pose[key]

        def move(t: float, _: float) -> None:
            self.pose[key] = v0 + (to - v0) * t
        return move

    # --- what plays by itself ---------------------------------------------------------
    def show(self, sign, ms: float) -> None:
        name, ms = sign if isinstance(sign, list) else (sign, ms)
        self.sign = (name, self.now + ms)

    def puff(self, name: str, x: float, y: float) -> None:
        self.puffs.append({"name": name, "x": x, "y": y, "t": self.now})

    def burst(self, n: int, x: float = 9, y: float = 1) -> None:
        for _ in range(n):
            self.bits.append({"what": self.rng.choice(art.art()["confetti"]), "x": x, "y": y,
                              "vx": self.rng.uniform(-22, 22), "vy": self.rng.uniform(-52, -20),
                              "g": 62.0, "left": self.rng.uniform(900, 1500)})

    def fall(self, name: str, n: int) -> None:
        for _ in range(n):
            self.bits.append({"what": name, "x": self.rng.uniform(-18, 34), "y": self.rng.uniform(-60, -28),
                              "vx": self.rng.uniform(-3, 3), "vy": self.rng.uniform(9, 16), "g": 0.0, "left": 6000.0})

    def _drift(self, ms: float) -> None:
        s = ms / 1000
        for b in self.bits:
            b["vy"] += b["g"] * s
            b["x"] += b["vx"] * s
            b["y"] += b["vy"] * s
            b["left"] -= ms
        self.bits = [b for b in self.bits if b["left"] > 0 and b["y"] < 9]

    def _puff_frame(self, p: dict) -> int | None:
        s = art.sprite(p["name"])
        number = int((self.now - p["t"]) / s["ms"])
        return number if number < len(s["frames"]) else None

    def _number(self, name: str, since: float) -> int:
        s = art.sprite(name)
        return int((self.now - since) / s["ms"]) % len(s["frames"]) if "frames" in s else 0

    # --- the picture ----------------------------------------------------------------------
    def reach(self) -> int:
        """How high he and what is over his head go, in art pixels from his
        feet: what he says is shown above that."""
        a, p = art.art(), self.pose
        top = 99 if p["hide"] else min(p["sq"], 0) - (2 if p["arms"] in ("high", "wave2", "tilt", "tilt2") else 0)
        if not p["hide"]:
            for kind, name, down in (("hats", p["hat"], p["sq"]), ("props", p["prop"], p["py"]), ("props", p["prop2"], 0)):
                if name:
                    top = min(top, a[kind][name]["at"][1] + down)
            top += _near(p["oy"]) + p["dy"]
        for name, x, y, _ in self.items.values():
            if x < art.BODY_W + 4 and x + len(art.frames_of(art.sprite(name))[0][0]) > -4:
                top = min(top, _near(y))
        if self.sign:
            top = min(top, 0) - len(art.frames_of(art.sprite(self.sign[0]))[0]) - 3
        return max(6, art.BODY_H + 1 - (0 if top == 99 else top))

    def view(self) -> dict:
        """The pose with everything around him, for art.frame()."""
        p = dict(self.pose)
        p["ox"], p["oy"] = _near(p["ox"]), _near(p["oy"])
        things = [(name, self._number(name, t), _near(x), _near(y)) for name, x, y, t in self.items.values()]
        for f in self.puffs:
            things.append((f["name"], self._puff_frame(f) or 0, _near(f["x"]), _near(f["y"])))
        if self.sign:
            name = self.sign[0]
            rows = art.frames_of(art.sprite(name))[0]
            top = 0
            if p["hat"]:
                top = min(0, art.art()["hats"][p["hat"]]["at"][1])
            things.append((name, self._number(name, 0), OVERHEAD[0] - len(rows[0]) // 2 + p["ox"],
                           OVERHEAD[1] - len(rows) + top + p["oy"] + p["dy"] + max(0, p["sq"])))
        for b in self.bits:
            things.append((b["what"], 0, _near(b["x"]), _near(b["y"])))
        if self.shake:
            by = self.shake if int(self.now / 45) % 2 else -self.shake
            p["ox"] += by
            things = [(name, number, x + by, y) for name, number, x, y in things]
        p["items"] = tuple(things)
        for key in ("kx", "ky", "gone", "wipe"):
            p[key] = round(p[key], 2)
        return p


def _near(v: float) -> int:
    """The closest whole number, halves up: the same in both programs."""
    return int((v + 0.5) // 1)
