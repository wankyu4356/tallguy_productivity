"""Draws the pictures of the setup wizard:  python installer/art.py

Clawd catching a parcel (the tall picture on the first and the last page) and
his face (the corner of the pages between). Every size is drawn on its own
grid of whole pixels, because Windows would blur one that is stretched; which
sizes a wizard needs at which display scaling is in Inno Setup's manual under
WizardImageFile and WizardSmallImageFile. The PNG files are committed: a
build does not need this.
"""
from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from app.tray import _PALETTE, clawd_grid  # noqa: E402

# (width, height, screen pixels per art pixel): 100 to 250 percent
WIZARD = ((202, 386, 6), (269, 515, 8), (336, 643, 10), (403, 772, 12), (430, 824, 13), (534, 1022, 16))
BADGE = ((58, 3), (77, 4), (97, 5), (116, 6), (124, 7), (159, 9))

# The colours of the home page's scene and of Clawd (app/static).
COLOURS = {
    "o": "#D97757", "l": "#F0A585", "d": "#B4573A", "k": "#2B2118", "x": "#2B2118",
    "w": "#FFFBF2", "y": "#F2B33D", "n": "#9A6A45", "N": "#7A5033",
    "S": "#F8CF6C", "e": "#E09A1F", "c": "#FFFFFF", "C": "#D7E9F5",
}
SKY = ((0.30, "#9FCBEA"), (0.52, "#B4D8F0"), (0.72, "#C9E4F5"), (1.0, "#DDEFF9"))
LEAF, LEAF_DARK, EARTH, PEBBLE = "#5DA05A", "#3F7A40", "#C99D63", "#AA834F"

CLAWD = """
....xx............xx....
...xooxxxxxxxxxxxxoox...
...xodolllooooooooddx...
....xolokooooookodox....
.....xookooooookodx.....
.....xooooooooooodx.....
.....xooooooooooodx.....
.....xooooooooooodx.....
.....xooooooooooodx.....
.....xddddddddddddx.....
......xoxoxxxxoxox......
......xdxdx..xdxdx......
.......x.x....x.x.......
"""
PARCEL = """
.....xxxxx.....
...xxoowooxx...
..xoooowoooox..
.xoooowwwoooox.
.xooowwwwwooox.
xoooowwwwwoooox
xxxxxxxxxxxxxxx
.x.....x.....x.
..x....x....x..
...x...x...x...
....x..x..x....
...xxxxxxxxx...
...xnnnynnnx...
...xnnnynnnx...
...xyyyyyyyx...
...xnnnynnnx...
...xNNNyNNNx...
...xxxxxxxxx...
"""
SUN = """
...e...
.......
..eee..
.eSSye.
eeSyyee
.eyyye.
..eee..
.......
...e...
"""
CLOUD = """
....cccc.....
..cccccccc...
.ccccccccccc.
ccccccccccccc
CCCCCCCCCCCCC
"""


def _rgb(colour: str) -> tuple[int, int, int]:
    return tuple(int(colour[i:i + 2], 16) for i in (1, 3, 5))


def wizard(width: int, height: int, cell: int) -> Image.Image:
    columns, rows = -(-width // cell), -(-height // cell)
    art = Image.new("RGB", (columns, rows))
    px = art.load()
    ground = rows - 9
    for y in range(rows):
        sky = next(colour for until, colour in SKY if y < ground * until or until == 1.0)
        for x in range(columns):
            px[x, y] = _rgb(sky)
            if y >= ground:
                depth = y - ground
                px[x, y] = _rgb(LEAF if depth < 3 else LEAF_DARK if depth == 3 else
                                PEBBLE if (x * 5 + depth * 3) % 14 == 0 else EARTH)
            elif y == ground - 1 and x % 5 in (0, 1):        # blades of grass
                px[x, y] = _rgb(LEAF)

    def put(shape: str, left: int, top: int) -> None:
        for dy, row in enumerate(shape.strip("\n").splitlines()):
            for dx, letter in enumerate(row):
                if letter != "." and 0 <= left + dx < columns and 0 <= top + dy < rows:
                    px[left + dx, top + dy] = _rgb(COLOURS[letter])

    put(SUN, 4, 5)
    put(CLOUD, columns - 12, 7)
    put(CLOUD, -5, 24)
    put(PARCEL, columns - 18, ground - 37)
    put(CLAWD, 3, ground - 12)
    return art.resize((columns * cell, rows * cell), Image.Resampling.NEAREST).crop((0, 0, width, height))


def badge(size: int, cell: int) -> Image.Image:
    face = Image.new("RGBA", (16, 16), (0, 0, 0, 0))
    for y, row in enumerate(clawd_grid("happy")):
        for x, letter in enumerate(row):
            if letter != ".":
                face.putpixel((x, y), _PALETTE[letter])
    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    margin = (size - 16 * cell) // 2
    out.paste(face.resize((16 * cell, 16 * cell), Image.Resampling.NEAREST), (margin, margin))
    return out


if __name__ == "__main__":
    for w, h, c in WIZARD:
        wizard(w, h, c).save(HERE / f"wizard_{w}.png", optimize=True)
    for s, c in BADGE:
        badge(s, c).save(HERE / f"badge_{s}.png", optimize=True)
