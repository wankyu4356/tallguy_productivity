"""Clawd's looks, one frame at a time.

The drawings are in app/static/js/clawd-art.js, which the pages use too. A
frame is a small grid of palette letters: he stands in the middle, with room
around him for whatever he is up to. app/static/js/clawd.js draws the same
frame from the same pose (tests/test_clawd.py compares the two).
"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from typing import Iterable

from app.utils.paths import resource_path

W, H = 76, 52               # the grid of one frame
BODY_W, BODY_H = 18, 10
BX, BY = 29, 38             # where the top-left of his 18 x 10 body is in it
CROP = (26, 29, 24, 21)     # just him: what icons and dialogs show

ALPHA = "123"               # see-through letters: never drawn over anything
OUTLINE = "x"

NEUTRAL = {
    "eyes": "open", "mouth": None, "cheeks": False, "arms": "down", "legs": "stand",
    "dy": 0,                # up and down within the frame
    "sq": 0,                # squashed (3 = flat as a pancake) or stretched (-2)
    "lean": 0,              # how far his head is to one side
    "rot": 0,               # quarter turns
    "back": False,          # turned away
    "hide": False,          # not there at all: only the things around him
    "prop": None, "prop2": None, "px": 0, "py": 0, "hat": None, "wear": None,
    "bite": 0,              # how many of three bites are gone from what he holds
    "ox": 0, "oy": 0,       # away from the middle of the frame
    "clip": None,           # nothing of him from this row down (he is in a hole)
    "kx": 1.0, "ky": 1.0,   # scaled: spinning, shrinking
    "gone": 0.0,            # blown away pixel by pixel
    "wipe": 0.0,            # beamed up from the feet
    "items": (),            # [name, x, y] or [name, frame, x, y], from his body's corner
    "flip": False,          # facing left
}

Cells = dict[tuple[int, int], str]


@lru_cache(maxsize=None)
def shared(name: str) -> dict:
    """One of the files he shares with the pages: JSON with whole-line comments."""
    text = resource_path("app", "static", "js", name).read_text(encoding="utf-8")
    text = re.sub(r"^\s*//.*$", "", text, flags=re.M)
    return json.loads(text[text.index("{"):text.rindex("}") + 1])


def art() -> dict:
    return shared("clawd-art.js")


@lru_cache(maxsize=None)
def _groups() -> dict[str, dict]:
    """Everything that can stand around him, by name."""
    a = art()
    puffs = {k: v for k, v in a["puffs"].items()}
    return {**{f"hat-{k}": v for k, v in a["hats"].items()}, **a["props"], **a["items"], **a["signs"], **puffs}


def sprite(name: str) -> dict:
    return _groups()[name]


def frames_of(s: dict) -> list[list[str]]:
    return s["frames"] if "frames" in s else [s["rows"]]


def _cells(rows: Iterable[str]) -> Cells:
    return {(x, y): c for y, row in enumerate(rows) for x, c in enumerate(row) if c != "."}


def outlined(cells: Cells) -> Cells:
    """With a dark line around it: every empty cell next to a solid one."""
    line = {}
    for (x, y), c in cells.items():
        if c in ALPHA:
            continue
        for p in ((x, y - 1), (x, y + 1), (x - 1, y), (x + 1, y)):
            if p not in cells:
                line[p] = OUTLINE
    return {**line, **cells}


@lru_cache(maxsize=512)
def _item(name: str, number: int, mirrored: bool) -> tuple[Cells, int, bool]:
    """(cells with the outline, width, behind him?)"""
    if len(name) == 1:                      # a bit of confetti
        return {(0, 0): name, (0, 1): name}, 1, False
    s = sprite(name)
    all_frames = frames_of(s)
    rows = all_frames[number % len(all_frames)]
    if mirrored and not s.get("nf"):
        rows = [row[::-1] for row in rows]
    cells = _cells(rows)
    return (outlined(cells) if s.get("line", 1) else cells), len(rows[0]), bool(s.get("back"))


# --- his body ------------------------------------------------------------------
_ARMS = {               # the upper row of (left, right); None = not beside him
    "down": (4, 4), "up": (1, 1), "high": (-1, -1), "out": (3, 3), "hold": (5, 5),
    "wave1": (4, 1), "wave2": (4, -1), "left": (-1, 4), "left1": (1, 4),
    "tilt": (1, 5), "tilt2": (5, 1), "point": (4, 2), "salute": (4, 0),
    "cover": (None, None), "peek": (None, None), "none": (None, None),
}


def _whole(v: float) -> int:
    """Rounded towards zero, the same in Python and in JavaScript."""
    return int(v)


def _body(p: dict) -> Cells:
    c: Cells = {}
    sq = p["sq"]
    top, half, low = sq, 6 + sq, max(0, sq) // 2
    left, right = 9 - half, 8 + half
    for y in range(top, 8):
        for x in range(left, right + 1):
            c[x, y] = "o"
    for y in range(top + 1, 8):
        c[right, y] = "d"
    for x in range(left, right + 1):
        c[x, 7] = "d"
    for x in (left + 1, left + 2, left + 3):
        c[x, top] = "l"
    c[left, top + 1] = "l"

    arms = p["arms"]
    a, b = _ARMS.get(arms, _ARMS["down"])
    if a is not None:
        a += low
        c[left - 2, a] = c[left - 1, a] = c[left - 2, a + 1] = "o"
        c[left - 1, a + 1] = "d"
        if a <= top - 1:
            c[left - 1, a + 2] = "o"
    if b is not None:
        b += low
        c[right + 1, b] = c[right + 2, b] = "o"
        c[right + 1, b + 1] = c[right + 2, b + 1] = "d"
        if b <= top - 1:
            c[right + 1, b + 2] = "o"
        if arms == "point":
            c[right + 3, b] = c[right + 4, b] = "o"
            c[right + 3, b + 1] = "d"

    feet = (left + 1, left + 3, right - 3, right - 1)
    legs = p["legs"]
    if legs == "sit":
        for x in (left + 1, left + 2, right - 2, right - 1):
            c[x, 8] = "d"
    else:
        for x in feet:
            c[x, 8] = "o"
        long = {"stand": (0, 1, 2, 3), "walkA": (0, 2), "walkB": (1, 3), "wide": (0, 1, 2, 3),
                "crouch": (), "tuck": ()}.get(legs, (0, 1, 2, 3))
        shift = {"swingA": (-1,) * 4, "swingB": (1,) * 4, "wide": (-1, 0, 0, 1),
                 "runA": (-1, 1, -1, 1), "runB": (1, -1, 1, -1),
                 "kickL": (-2, 0, 0, 0), "kickR": (0, 0, 0, 2)}.get(legs, (0,) * 4)
        for i in long:
            c[feet[i] + shift[i], 8 if legs in ("kickL", "kickR") and shift[i] else 9] = "d"
    if not p["back"]:
        _face(c, p, left, right, min(top + 2, 6), _whole(sq / 2))
    return c


def _face(c: Cells, p: dict, left: int, right: int, e: int, spread: int) -> None:
    """Eyes at rows e and e + 1, the mouth below them."""
    a, b = 5 - spread, 12 + spread
    eyes = p["eyes"]

    def dots(letter: str, *at: tuple[int, int]) -> None:
        """Mirrored: the same for the left eye (counted from a) and the right (b)."""
        for x, y in at:
            c[a + x, e + y] = letter
            c[b - x, e + y] = letter

    if eyes in ("blink", "sleep"):
        dots("k", (-1, 1), (0, 1))
    elif eyes == "happy":
        dots("k", (0, 0), (-1, 1), (1, 1))
    elif eyes == "sad":
        dots("k", (0, 1), (0, 2), (-1, 0), (0, -1))
    elif eyes == "cry":
        dots("k", (-1, 1), (0, 1), (1, 1))
        dots("U", (0, 2), (0, 3), (0, 4))
    elif eyes == "angry":
        dots("k", (0, 1), (0, 0), (-1, -1), (1, 0))
    elif eyes == "squint":
        dots("k", (-1, 0), (0, 1), (-1, 2))
    elif eyes == "dead":
        dots("k", (-1, 0), (1, 0), (0, 1), (-1, 2), (1, 2))
    elif eyes == "star":
        dots("y", (0, 0), (-1, 1), (1, 1), (0, 2))
        dots("s", (0, 1))
    elif eyes == "love":
        dots("r", (-1, 0), (1, 0), (-1, 1), (0, 1), (1, 1), (0, 2))
    elif eyes == "tired":
        dots("k", (-1, 0), (0, 0), (1, 0), (0, 1))
    elif eyes == "dizzy":
        for x, y in ((a, 0), (a - 1, 1), (b, 1), (b + 1, 0)):
            c[x, e + y] = "k"
    elif eyes == "wide":
        for x in (a - 1, a, b, b + 1):
            c[x, e] = c[x, e + 1] = "k"
        c[a - 1, e] = c[b, e] = "s"
    elif eyes == "wink":
        c[a, e] = c[a, e + 1] = "k"
        for x, y in ((b, 0), (b - 1, 1), (b + 1, 1)):
            c[x, e + y] = "k"
    elif eyes != "none":
        dx = {"left": -1, "right": 1}.get(eyes, 0)
        dy = {"up": -1, "down": 1}.get(eyes, 0)
        for x in (a, b):
            c[x + dx, e + dy] = c[x + dx, e + 1 + dy] = "k"

    if p["cheeks"] or eyes in ("happy", "love"):
        c[left, e + 2] = c[right, e + 2] = "p"

    mouth, m = p["mouth"], e + 2
    if mouth == "o":
        for x in (8, 9):
            c[x, m] = c[x, m + 1] = "k"
    elif mouth == "smile":
        c[7, m] = c[10, m] = c[8, m + 1] = c[9, m + 1] = "k"
    elif mouth == "open":
        for x in (7, 8, 9, 10):
            c[x, m] = "k"
        for x in (8, 9):
            c[x, m + 1] = "r"
    elif mouth == "shout":
        for x in (7, 8, 9, 10):
            c[x, m - 1] = c[x, m] = "k"
        for x in (8, 9):
            c[x, m + 1] = "r"
    elif mouth == "flat":
        c[8, m] = c[9, m] = "k"
    elif mouth == "cat":
        c[6, m] = c[7, m + 1] = c[8, m + 1] = c[10, m + 1] = c[11, m] = c[9, m] = "k"
        c[9, m + 1] = "k"
        c[9, m] = "o"
    elif mouth == "tongue":
        for x in (7, 8, 9, 10):
            c[x, m] = "k"
        c[9, m + 1] = c[10, m + 1] = "r"
    elif mouth == "chew":
        c[7, m] = c[8, m] = c[9, m] = c[10, m] = "k"
    elif mouth == "wavy":
        c[7, m] = c[9, m] = c[8, m + 1] = c[10, m + 1] = "k"

    if p["arms"] == "cover":
        for x0 in (a - 1, b - 1):
            for x in range(3):
                c[x0 + x, e] = c[x0 + x, e + 1] = "l"
                c[x0 + x, e + 2] = "d"
    elif p["arms"] == "peek":
        for x in range(3):
            c[a - 1 + x, e] = c[a - 1 + x, e + 1] = "l"
            c[a - 1 + x, e + 2] = "d"
            c[b - 1 + x, e + 2] = "l"
            c[b - 1 + x, e + 3] = "d"


def _wearing(c: Cells, s: dict, dx: int = 0, dy: int = 0, number: int = 0, bite: int = 0) -> None:
    all_frames = frames_of(s)
    rows = all_frames[number % len(all_frames)]
    x0, y0 = s["at"][0] + dx, s["at"][1] + dy
    left = len(rows[0]) * (3 - bite)
    for (x, y), letter in _cells(rows).items():
        at = (x0 + x, y0 + y)
        if (letter in ALPHA and at in c) or (bite and (x + y % 2) * 3 >= left):
            continue
        c[at] = letter


def _speck(x: int, y: int) -> float:
    """A fixed "random" number for a pixel, the same in both programs."""
    return ((x * 73 + y * 151 + x * y * 37) % 101) / 101


def _himself(p: dict) -> Cells:
    a = art()
    c = _body(p)
    sq = p["sq"]
    if p["wear"]:
        for name in p["wear"].split("+"):
            s = a["wear"][name]
            number = p.get("beat", 0)
            if s.get("back"):
                behind: Cells = {}
                _wearing(behind, s, 0, max(0, sq), number)
                c = {**behind, **c}
            else:
                _wearing(c, s, 0, min(max(0, sq), 4), number)
    for prop, dx, dy, bite in ((p["prop2"], 0, 0, 0), (p["prop"], p["px"], p["py"], p["bite"])):
        if prop:
            _wearing(c, a["props"][prop], dx, dy, p.get("beat", 0), bite)
    if p["hat"]:
        _wearing(c, a["hats"][p["hat"]], 0, sq)
    if p["lean"]:
        far = p["lean"]
        near = _whole(far / 2)
        c = {(x + (far if y <= sq + 3 else near if y <= 6 else 0), y): v for (x, y), v in c.items()}
    if p["rot"] % 4:                            # on his side or his head, still on the floor
        turned = {1: lambda x, y: (13 - y, x - 7), 2: lambda x, y: (17 - x, 9 - y),
                  3: lambda x, y: (y + 4, 10 - x)}[p["rot"] % 4]
        c = {turned(x, y): v for (x, y), v in c.items()}
    if p["kx"] != 1 or p["ky"] != 1:
        c = _scaled(c, p["kx"], p["ky"])
    return outlined(c)


def _scaled(c: Cells, kx: float, ky: float) -> Cells:
    """Scaled about the middle of his feet; a negative kx shows his other side."""
    if abs(kx) < 0.05 or ky < 0.05 or not c:
        return {}
    xs, ys = [x for x, _ in c], [y for _, y in c]
    out: Cells = {}
    reach = int(max(abs(min(xs) - 8.5), abs(max(xs) - 8.5)) * abs(kx)) + 2
    for y in range(int(9 - (9 - min(ys)) * ky) - 1, max(ys) + 2):
        sy = round(9 - (9 - y) / ky - 0.001)
        for x in range(9 - reach, 9 + reach):
            v = c.get((int((x - 8.5) / kx + 9), sy))
            if v:
                out[x, y] = v
    return out


def frame(pose: dict) -> Cells:
    """The whole scene as {(x, y): letter}, within W x H."""
    p = {**NEUTRAL, **pose}
    flip = bool(p["flip"])
    behind, before = [], []
    for item in p["items"]:
        name, number, x, y = item if len(item) == 4 else (item[0], 0, item[1], item[2])
        cells, width, back = _item(name, int(number), flip)
        x0 = BX + int(x)
        (behind if back else before).append((cells, W - x0 - width if flip else x0, BY + int(y)))

    layers = behind
    if not p["hide"]:
        him = _himself(p)
        ox, oy = int(p["ox"]), int(p["oy"]) + p["dy"]
        him = {(x + ox, y + oy): v for (x, y), v in him.items()}
        if p["clip"] is not None:
            him = {at: v for at, v in him.items() if at[1] < p["clip"]}
        if p["wipe"]:
            ys = [y for _, y in him]
            if ys:
                line = max(ys) + 1 - p["wipe"] * (max(ys) - min(ys) + 1)
                him = {(x, y): ("s" if y >= line - 1 and (x + y) % 2 else v)
                       for (x, y), v in him.items() if y < line}
        if p["gone"]:
            him = _blown(him, p["gone"])
        if flip:
            him = {(W - 1 - 2 * BX - x, y): v for (x, y), v in him.items()}
        layers = layers + [(him, BX, BY)]
    grid: Cells = {}
    for cells, x0, y0 in layers + before:
        for (x, y), v in cells.items():
            at = (x0 + x, y0 + y)
            if 0 <= at[0] < W and 0 <= at[1] < H and not (v in ALPHA and at in grid):
                grid[at] = v
    return grid


def _blown(c: Cells, t: float) -> Cells:
    """Taken by the wind from the front to the back, pixel by pixel."""
    out: Cells = {}
    for (x, y), v in c.items():
        begins = (1 - (x + 2) / 22) * 0.45 + _speck(x, y) * 0.25
        late = t - begins
        if late <= 0:
            out[x, y] = v
        elif late < 0.3:
            out[int(x + late * 40), int(y - late * (10 + 24 * _speck(y, x)))] = v
    return out


# --- as a picture ----------------------------------------------------------------
@lru_cache(maxsize=None)
def _palette() -> dict[str, tuple[int, int, int, int]]:
    out = {}
    for letter, code in art()["colors"].items():
        v = code.lstrip("#")
        out[letter] = tuple(int(v[i:i + 2], 16) for i in range(0, len(v), 2))
        if len(v) == 6:
            out[letter] += (255,)
    return out


def picture(pose: dict, scale: int = 1, crop: tuple[int, int, int, int] | None = None):
    """The frame as a Pillow image, each art pixel `scale` pixels wide."""
    from PIL import Image

    x0, y0, w, h = crop or (0, 0, W, H)
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    px, colours = im.load(), _palette()
    for (x, y), v in frame(pose).items():
        if 0 <= x - x0 < w and 0 <= y - y0 < h:
            px[x - x0, y - y0] = colours[v]
    return im.resize((w * scale, h * scale), Image.Resampling.NEAREST) if scale > 1 else im
