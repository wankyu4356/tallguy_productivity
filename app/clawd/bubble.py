"""What Clawd says on the desktop, as a picture: a pixel speech bubble like the
one on the pages (.clawd-bubble in style.css), drawn with the same fonts."""
from __future__ import annotations

from functools import lru_cache
from typing import NamedTuple

from app.utils.paths import resource_path

INK, PAPER, DROP = (43, 33, 24, 255), (255, 255, 255, 255), (43, 33, 24, 51)


class Face(NamedTuple):
    """A bitmap font, which can be drawn at one size only, and what fits it."""
    file: str
    load: int           # the size it has to be asked for at
    px: int             # the size it comes out at
    line: int
    up: int             # from the top of the line to the foot of the letters
    edge: int           # the frame: one pixel of the grid
    widest: int         # of the text


SMALL = Face("Galmuri11Bitmap-Regular.ttf", 16, 12, 18, 14, 3, 236)
LARGE = Face("Galmuri14Bitmap-Regular.ttf", 21, 15, 22, 17, 4, 290)


class Look(NamedTuple):
    """How big the words are: a font, and how often each of its pixels."""
    face: Face = SMALL
    scale: int = 1


def look(zoom: float) -> Look:
    """What reads well on a screen with that scaling (1.5 = 150 %)."""
    for limit, face, scale in ((1.2, SMALL, 1), (1.4, LARGE, 1), (2.2, SMALL, 2), (2.7, LARGE, 2), (3.3, SMALL, 3)):
        if zoom < limit:
            return Look(face, scale)
    return Look(LARGE, 3)


@lru_cache(maxsize=None)
def _fonts(face: Face) -> list:
    from PIL import ImageFont
    fonts = []
    ours = resource_path("app", "static", "fonts", "galmuri", face.file)
    for path, size in ((str(ours), face.load), ("malgun.ttf", face.px)):
        try:
            fonts.append(ImageFont.truetype(path, size, layout_engine=ImageFont.Layout.BASIC))
        except OSError:
            pass
    return fonts or [ImageFont.load_default()]


@lru_cache(maxsize=8192)
def _font_of(letter: str, face: Face):
    """The first font that has it: the title of an article may hold rare
    characters. None when no font does."""
    for font in _fonts(face):
        if letter.isspace() or bytes(font.getmask(letter)) != bytes(font.getmask("\uffff")):
            return font
    return None


@lru_cache(maxsize=8192)
def width(text: str, face: Face = SMALL) -> int:
    return sum(round(font.getlength(c)) for c in text if (font := _font_of(c, face)))


@lru_cache(maxsize=64)
def wrapped(text: str, face: Face = SMALL) -> tuple[str, ...]:
    """In lines, broken between words, or within one that is too long."""
    lines, line = [], ""
    for word in text.split(" "):
        longer = f"{line} {word}" if line else word
        if width(longer, face) <= face.widest:
            line = longer
            continue
        if line:
            lines.append(line)
        while width(word, face) > face.widest:
            n = next(i for i in range(len(word), 0, -1) if i == 1 or width(word[:i], face) <= face.widest)
            lines.append(word[:n])
            word = word[n:]
        line = word
    return tuple([*lines, line])


def size(text: str, look: Look = Look()) -> tuple[int, int]:
    """Of the whole picture: text, padding, frame, shadow, tail."""
    face, lines = look.face, wrapped(text, look.face)
    e = face.edge
    return ((max(width(x, face) for x in lines) + 12 * e) * look.scale,
            (len(lines) * face.line + 10 * e) * look.scale)


def place(text: str, look: Look, middle: float, top: float, bottom: float,
          area: tuple[int, int, int, int]) -> tuple[int, int, int, bool]:
    """(left, top, where along it the tail is, whether it hangs below him).
    `middle`: his; `top`: the upper end of whatever he is up to; `bottom`: his feet."""
    w, h = size(text, look)
    s, e = look.scale, look.face.edge
    left, highest, right, lowest = area
    x = max(left, min(right - w, middle - w / 2))
    below = top - h < highest and bottom + h <= lowest
    y = bottom + s if below else max(highest, top - h)
    tail = round((middle - x) / s)
    return round(x), round(y), max(5 * e, min(w // s - 5 * e, tail)), below


def draw(text: str, letters: int, look: Look = Look(), tail: int | None = None, below: bool = False):
    """The bubble with the first `letters` letters of the text in it, as a
    Pillow image."""
    from PIL import Image, ImageDraw

    face, scale = look
    e = face.edge
    w, h = (v // scale for v in size(text, look))
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.fontmode = "1"
    x0, y0, x1 = 2 * e, (4 if below else 2) * e, w - 2 * e - 1
    y1 = h - (2 if below else 4) * e - 1

    def box(a: int, b: int, c: int, f: int, colour) -> None:
        d.rectangle((a, b, c, f), fill=colour)

    # the shadow, then the frame with its corners cut, then the paper
    box(x0 + e, y0 + e, x1 + e, y1 + 2 * e, DROP)
    box(x1 + e + 1, y0 + e, x1 + 2 * e, y1 + e, DROP)
    box(x0, y0 - e, x1, y1 + e, INK)
    box(x0 - e, y0, x1 + e, y1, INK)
    box(x0, y0, x1, y1, PAPER)

    t = (w // 2 if tail is None else tail) // e * e
    if below:
        box(t - 2 * e, y0 - 2 * e, t + 2 * e - 1, y0 - 1, INK)
        box(t - e, y0 - 3 * e, t + e - 1, y0 - 2 * e - 1, INK)
        box(t - e, y0 - 2 * e, t + e - 1, y0 - 1, PAPER)
    else:
        box(t - 2 * e, y1 + 1, t + 2 * e - 1, y1 + 2 * e, INK)
        box(t - e, y1 + 2 * e + 1, t + e - 1, y1 + 3 * e, INK)
        box(t - e, y1 + 1, t + e - 1, y1 + 2 * e, PAPER)

    left, y = letters, y0 + 2 * e
    for line in wrapped(text, face):
        x = x0 + 4 * e
        for c in line[:max(0, left)]:
            font = _font_of(c, face)
            if font:
                d.text((x, y + face.up), c, font=font, fill=INK, anchor="ls")
                x += width(c, face)
        left -= len(line) + 1                   # the space at the break is said too
        y += face.line
    return im.resize((w * scale, h * scale), Image.Resampling.NEAREST) if scale > 1 else im
