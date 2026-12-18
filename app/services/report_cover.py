"""Cover, page colour and contents look of the merged clipping PDF.

The report borrows Claude's own look: warm ivory paper, a serif headline,
plain sans-serif text, hairline rules and a single clay accent. The cover
carries one illustration in Anthropic's editorial manner: a flat clay field,
an irregular ivory sheet on it and a few thick, slightly uneven near-black
brush lines. The subject is a news page held by a paper clip.

Article pages come from the browser's print engine with white backgrounds
already painted, so the paper colour is laid over them in Multiply mode:
white turns ivory, text and pictures stay as they are (a PDF 1.4 blend mode
current viewers support). REPORT_PARCHMENT=false keeps every page white,
which saves toner when printed.

The brush wobble comes from a random generator seeded with the date, so
rebuilding a day's report draws the same cover.
"""
from __future__ import annotations

import io
import math
import random
from dataclasses import dataclass, field
from datetime import datetime

from pypdf import PdfReader, Transformation
from reportlab.lib.colors import Color, HexColor
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfgen.canvas import FILL_NON_ZERO, Canvas

from app.models.schemas import ClassifiedOutput
from app.services import report_fonts
from app.utils.logging import get_logger
from app.utils.paths import resource_path

logger = get_logger(__name__)

# --- Claude's palette ----------------------------------------------------------
PAPER_HEX = "#F5F4ED"          # page
PAPER = HexColor(PAPER_HEX)
IVORY = HexColor("#FAF9F5")    # the sheet in the illustration
INK_HEX = "#141413"
INK = HexColor(INK_HEX)        # text and brush lines
INK_2 = HexColor("#3D3D3A")    # secondary text
INK_3_HEX = "#73726C"
INK_3 = HexColor(INK_3_HEX)    # captions, meta
RULE = HexColor("#DEDCD1")     # hairlines
LEADER = HexColor("#B7B5AA")   # dot leaders
CLAY_HEX = "#D97757"
CLAY = HexColor(CLAY_HEX)      # the one accent
CLAY_TEXT_HEX = "#C15F3C"      # clay dark enough for small text on ivory
CLAY_TEXT = HexColor(CLAY_TEXT_HEX)

_WEEKDAYS = "월화수목금토일"
_TAU = math.tau
_CI = ("app", "static", "img", "uamco-ci.png")
_CI_RATIO = 704 / 205


# ---------------------------------------------------------------------------
# Text
# ---------------------------------------------------------------------------

def _has_glyph(font: str, ch: str) -> bool:
    face = getattr(pdfmetrics.getFont(font), "face", None)
    cmap = getattr(face, "charToGlyph", None)
    return True if cmap is None else ord(ch) in cmap


def _runs(text: str, chain: tuple[str, ...]) -> list[list[str]]:
    """[font, chunk] runs: each character in the first font of the chain that
    has it (the serif has no Hangul, so Korean falls through to the sans)."""
    out: list[list[str]] = []
    for ch in text:
        font = next((f for f in chain if ch.isspace() or _has_glyph(f, ch)), chain[-1])
        if out and out[-1][0] == font:
            out[-1][1] += ch
        else:
            out.append([font, ch])
    return out


def text_width(text: str, chain: tuple[str, ...], size: float, tracking: float = 0.0) -> float:
    runs = _runs(text, chain)
    width = sum(pdfmetrics.stringWidth(t, f, size) for f, t in runs)
    return width + tracking * size * max(len(text) - 1, 0)


def draw_text(c: Canvas, x: float, y: float, text: str, chain: tuple[str, ...], size: float,
              color: Color, align: str = "left", tracking: float = 0.0) -> float:
    """Draw text with per-character font fallback; tracking is in em. Returns the width."""
    width = text_width(text, chain, size, tracking)
    if align == "center":
        x -= width / 2
    elif align == "right":
        x -= width
    c.setFillColor(color)
    space = tracking * size
    for font, chunk in _runs(text, chain):
        c.setFont(font, size)
        c.drawString(x, y, chunk, charSpace=space)
        x += pdfmetrics.stringWidth(chunk, font, size) + space * len(chunk)
    return width


def fit_text(text: str, chain: tuple[str, ...], size: float, width: float) -> str:
    if text_width(text, chain, size) <= width:
        return text
    while text and text_width(text + "…", chain, size) > width:
        text = text[:-1]
    return text.rstrip() + "…"


def parse_date(text: str) -> datetime | None:
    for fmt in ("%Y.%m.%d", "%Y-%m-%d", "%Y%m%d"):
        try:
            return datetime.strptime((text or "").strip(), fmt)
        except ValueError:
            continue
    return None


def date_label(date_str: str, long: bool = True) -> str:
    """'2026년 12월 18일 금요일' (long) or '2026.12.18 금요일'."""
    when = parse_date(date_str)
    if when is None:
        return date_str
    day = f"{_WEEKDAYS[when.weekday()]}요일"
    return f"{when.year}년 {when.month}월 {when.day}일 {day}" if long else f"{when:%Y.%m.%d} {day}"


# ---------------------------------------------------------------------------
# The brush: thick, slightly uneven, round-ended strokes
# ---------------------------------------------------------------------------

def _catmull(anchors: list[tuple[float, float]], closed: bool = False,
             step: float = 1.6) -> list[tuple[float, float]]:
    """Points about `step` apart along a Catmull-Rom curve through the anchors."""
    n = len(anchors)
    pts: list[tuple[float, float]] = []
    for i in range(n if closed else n - 1):
        p0 = anchors[(i - 1) % n] if (closed or i > 0) else anchors[0]
        p1, p2 = anchors[i % n], anchors[(i + 1) % n]
        p3 = anchors[(i + 2) % n] if (closed or i + 2 < n) else anchors[-1]
        k = max(2, int(math.dist(p1, p2) / step))
        for j in range(k):
            t = j / k
            t2, t3 = t * t, t * t * t
            pts.append(tuple(
                0.5 * (2 * p1[d] + (p2[d] - p0[d]) * t
                       + (2 * p0[d] - 5 * p1[d] + 4 * p2[d] - p3[d]) * t2
                       + (3 * p1[d] - p0[d] - 3 * p2[d] + p3[d]) * t3)
                for d in (0, 1)))
    if not closed:
        pts.append(anchors[-1])
    return pts


class Brush:
    def __init__(self, c: Canvas, seed: str):
        self.c = c
        self.r = random.Random(seed)

    def _wave(self):
        """Smooth noise in [-1, 1] along a stroke (t from 0 to 1)."""
        parts = [(0.55, self.r.uniform(0.5, 1.1), self.r.uniform(0, _TAU)),
                 (0.30, self.r.uniform(1.6, 2.6), self.r.uniform(0, _TAU)),
                 (0.15, self.r.uniform(3.2, 4.8), self.r.uniform(0, _TAU))]
        return lambda t: sum(a * math.sin(_TAU * f * t + p) for a, f, p in parts)

    def wobble(self, pts: list[tuple[float, float]], amount: float) -> list[tuple[float, float]]:
        """Shift a line sideways by a smooth, hand-like drift."""
        if len(pts) < 3 or amount <= 0:
            return pts
        wave = self._wave()
        total = sum(math.dist(a, b) for a, b in zip(pts, pts[1:])) or 1.0
        out, run = [], 0.0
        for i, (x, y) in enumerate(pts):
            if i:
                run += math.dist(pts[i - 1], pts[i])
            a, b = pts[max(i - 1, 0)], pts[min(i + 1, len(pts) - 1)]
            length = math.dist(a, b) or 1.0
            nx, ny = -(b[1] - a[1]) / length, (b[0] - a[0]) / length
            d = amount * wave(run / total)
            out.append((x + nx * d, y + ny * d))
        return out

    def stroke(self, pts: list[tuple[float, float]], width: float, color: Color = INK,
               vary: float = 0.18) -> None:
        """Fill the outline of a brush line of about `width` along pts."""
        if len(pts) < 2:
            return
        c = self.c
        wave = self._wave()
        total = sum(math.dist(a, b) for a, b in zip(pts, pts[1:])) or 1.0
        left, right, half = [], [], []
        run = 0.0
        for i, (x, y) in enumerate(pts):
            if i:
                run += math.dist(pts[i - 1], pts[i])
            a, b = pts[max(i - 1, 0)], pts[min(i + 1, len(pts) - 1)]
            length = math.dist(a, b) or 1.0
            nx, ny = -(b[1] - a[1]) / length, (b[0] - a[0]) / length
            w = width * (1 + vary * wave(run / total)) / 2
            half.append(w)
            left.append((x + nx * w, y + ny * w))
            right.append((x - nx * w, y - ny * w))
        p = c.beginPath()
        p.moveTo(*left[0])
        for q in left[1:]:
            p.lineTo(*q)
        for q in reversed(right):
            p.lineTo(*q)
        p.close()
        c.setFillColor(color)
        c.drawPath(p, stroke=0, fill=1, fillMode=FILL_NON_ZERO)
        c.circle(pts[0][0], pts[0][1], half[0], stroke=0, fill=1)
        c.circle(pts[-1][0], pts[-1][1], half[-1], stroke=0, fill=1)


def _paperclip(x: float, y: float, w: float) -> list[tuple[float, float]]:
    """Centre line of a paper clip standing upright, its bottom-left at (x, y)
    and `w` wide: an outer loop, a top bend and a smaller inner loop."""
    def arc(cx, cy, r, a0, a1, n=18):
        return [(cx + r * math.cos(a0 + (a1 - a0) * k / n), cy + r * math.sin(a0 + (a1 - a0) * k / n))
                for k in range(n + 1)]

    def line(a, b, n=10):
        return [(a[0] + (b[0] - a[0]) * k / n, a[1] + (b[1] - a[1]) * k / n) for k in range(n + 1)]

    u = w
    pts = line((0, 2.55 * u), (0, 0.5 * u))
    pts += arc(0.5 * u, 0.5 * u, 0.5 * u, math.pi, 2 * math.pi)[1:]
    pts += line((u, 0.5 * u), (u, 3.0 * u))[1:]
    pts += arc(0.64 * u, 3.0 * u, 0.36 * u, 0, math.pi)[1:]
    pts += line((0.28 * u, 3.0 * u), (0.28 * u, 0.86 * u))[1:]
    pts += arc(0.5 * u, 0.86 * u, 0.22 * u, math.pi, 2 * math.pi)[1:]
    pts += line((0.72 * u, 0.86 * u), (0.72 * u, 2.3 * u))[1:]
    return [(x + px, y + py) for px, py in pts]


def _sheet(w: float, h: float, rng: random.Random) -> list[tuple[float, float]]:
    """Outline of a slightly irregular sheet centred on (0, 0)."""
    hw, hh = w / 2, h / 2
    k = 0.09
    corners = [(-hw, -hh), (hw, -hh), (hw, hh), (-hw, hh)]
    anchors = []
    for i, (cx, cy) in enumerate(corners):
        nx_, ny_ = corners[(i + 1) % 4]
        px_, py_ = corners[(i - 1) % 4]
        cx, cy = cx + rng.uniform(-w * 0.02, w * 0.02), cy + rng.uniform(-h * 0.02, h * 0.02)
        anchors.append((cx + (px_ - cx) * k, cy + (py_ - cy) * k))
        anchors.append((cx + (nx_ - cx) * k, cy + (ny_ - cy) * k))
        anchors.append((cx + (nx_ - cx) * 0.5 + rng.uniform(-w * 0.012, w * 0.012),
                        cy + (ny_ - cy) * 0.5 + rng.uniform(-h * 0.012, h * 0.012)))
    return _catmull(anchors, closed=True, step=2.0)


def _illustration(c: Canvas, x: float, y: float, w: float, h: float, seed: str) -> None:
    """Clay field, an ivory news page and the clip that holds it."""
    rng = random.Random(seed)
    brush = Brush(c, seed)
    c.saveState()
    frame = c.beginPath()
    frame.roundRect(x, y, w, h, 10)
    c.clipPath(frame, stroke=0, fill=0)
    c.setFillColor(CLAY)
    c.rect(x, y, w, h, stroke=0, fill=1)

    line_w = h * 0.026
    sw, sh = h * 0.58, h * 0.70
    c.saveState()
    c.translate(x + w * 0.52, y + h * 0.43)
    c.rotate(-6)
    outline = _sheet(sw, sh, rng)
    page = c.beginPath()
    page.moveTo(*outline[0])
    for q in outline[1:]:
        page.lineTo(*q)
    page.close()
    c.setFillColor(IVORY)
    c.drawPath(page, stroke=0, fill=1)
    # headline, then lines of text of uneven length
    left = -sw * 0.32
    brush.stroke(brush.wobble(_catmull([(left, sh * 0.20), (sw * 0.08, sh * 0.205), (sw * 0.30, sh * 0.20)]),
                              0.6), line_w * 1.45)
    for end, step in ((0.30, 0.06), (0.22, -0.06), (0.30, -0.18), (0.05, -0.30)):
        yy = sh * step
        brush.stroke(brush.wobble(_catmull([(left, yy), ((left + sw * end) / 2, yy + rng.uniform(-0.8, 0.8)),
                                            (sw * end, yy)]), 0.5), line_w * 0.78)
    # the clip, over the top edge
    c.saveState()
    c.translate(-sw * 0.22, sh * 0.5 - h * 0.15)
    c.rotate(9)
    brush.stroke(brush.wobble(_paperclip(0, 0, h * 0.09), 0.45), line_w * 0.95)
    c.restoreState()
    c.restoreState()

    # a few solid dots in the field
    c.setFillColor(INK)
    for fx, fy, fr in ((0.29, 0.72, 0.022), (0.74, 0.80, 0.016), (0.77, 0.22, 0.019)):
        c.circle(x + w * fx, y + h * fy, h * fr, stroke=0, fill=1)
    c.restoreState()


# ---------------------------------------------------------------------------
# The cover
# ---------------------------------------------------------------------------

@dataclass
class Cover:
    date_str: str
    total: int
    pages: int = 0                       # pages in the whole report; 0 = unknown
    sections: list[tuple[str, int]] = field(default_factory=list)   # (heading, articles)
    paper: bool = True


def sections(classification: ClassifiedOutput | None, included: set[str]) -> list[tuple[str, int]]:
    """Articles under each top heading, counting only those in the report."""
    out = []
    for cat in (classification.categories if classification else []):
        ids = set(cat.articles)
        for sub in cat.subcategories:
            ids.update(sub.articles)
            for item in sub.sub_items:
                ids.update(item.articles)
        out.append((cat.name, len(ids & included)))
    return out


def _ci(c: Canvas, x: float, y: float, height: float) -> float:
    path = resource_path(*_CI)
    if not path.exists():
        return 0.0
    c.drawImage(str(path), x, y, width=height * _CI_RATIO, height=height, mask="auto")
    return height * _CI_RATIO


def render(cover: Cover) -> bytes:
    """Draw the one-page cover and return it as PDF bytes."""
    F = report_fonts.get()
    serif = (F.display, F.sans_bold)
    num = (F.text_medium, F.sans)
    W, H = A4
    M = 56
    buf = io.BytesIO()
    c = Canvas(buf, pagesize=A4, pageCompression=1)
    if cover.paper:
        c.setFillColor(PAPER)
        c.rect(0, 0, W, H, stroke=0, fill=1)

    # masthead: CI and the date, over a hairline
    top = H - 50
    _ci(c, M, top - 26, 26)
    draw_text(c, W - M, top - 17, date_label(cover.date_str), (F.text, F.sans), 9.5, INK_3, "right")
    c.setStrokeColor(RULE)
    c.setLineWidth(0.6)
    c.line(M, top - 42, W - M, top - 42)

    # headline
    y = top - 92
    draw_text(c, M, y, "더벨 뉴스 클리핑", (F.sans_bold,), 10.5, CLAY_TEXT, tracking=0.02)
    y -= 62
    draw_text(c, M - 2, y, "Daily News", serif, 60, INK, tracking=-0.015)
    y -= 62
    draw_text(c, M - 2, y, "Clipping", serif, 60, INK, tracking=-0.015)
    y -= 38
    draw_text(c, M, y, "오늘 챙겨 볼 더벨 기사를 분야별로 모았습니다.", (F.sans,), 12, INK_2)

    # illustration
    ill_h = 216
    y -= 28 + ill_h
    _illustration(c, M, y, W - 2 * M, ill_h, f"cover:{cover.date_str}")

    # what's inside
    y -= 40
    draw_text(c, M, y, "오늘의 기사", (F.sans_bold,), 12, INK)
    meta = f"{cover.total}건" + (f" · {cover.pages}쪽" if cover.pages else "")
    draw_text(c, W - M, y, meta, num, 10, INK_3, "right")
    y -= 10
    c.setStrokeColor(INK)
    c.setLineWidth(0.8)
    c.line(M, y, W - M, y)
    rows = cover.sections
    row_h = 21 if len(rows) <= 7 else max(14, 150 / len(rows))
    if rows:
        for i, (name, count) in enumerate(rows):
            base = y - row_h + 6.5
            muted = count == 0
            draw_text(c, M, base, f"{i + 1:02d}", num, 10, INK_3)
            draw_text(c, M + 30, base, fit_text(name, (F.sans,), 11, W - 2 * M - 90), (F.sans,), 11,
                      INK_3 if muted else INK)
            draw_text(c, W - M, base, "—" if muted else f"{count}", num, 11,
                      INK_3 if muted else INK, "right")
            y -= row_h
            c.setStrokeColor(RULE)
            c.setLineWidth(0.5)
            c.line(M, y, W - M, y)
    else:
        draw_text(c, M, y - 16, "분류 없이 모은 기사입니다.", (F.sans,), 11, INK_3)

    # footer
    c.setStrokeColor(RULE)
    c.setLineWidth(0.5)
    c.line(M, 60, W - M, 60)
    draw_text(c, M, 44, "출처 더벨(thebell) · 유암코 사내 참고용", (F.sans,), 8, INK_3)
    draw_text(c, W - M, 44, "News Clipper", (F.text, F.sans), 8.5, INK_3, "right")

    c.showPage()
    c.save()
    return buf.getvalue()


# ---------------------------------------------------------------------------
# Contents pages
# ---------------------------------------------------------------------------

def toc_page_painter(date_str: str, paper: bool):
    """onPage callback for the contents pages: paper colour and a running head."""
    label = date_label(date_str, long=False)

    def paint(c: Canvas, doc) -> None:
        F = report_fonts.get()
        w, h = doc.pagesize
        c.saveState()
        if paper:
            c.setFillColor(PAPER)
            c.rect(0, 0, w, h, stroke=0, fill=1)
        left, right = doc.leftMargin, w - doc.rightMargin
        top = h - 12 * mm
        _ci(c, left, top - 5 * mm, 5 * mm)
        head = "Daily News Clipping" + (f"  ·  {label}" if label else "")
        draw_text(c, right, top - 3.6 * mm, head, (F.text, F.sans), 8.5, INK_3, "right")
        c.setStrokeColor(RULE)
        c.setLineWidth(0.5)
        c.line(left, top - 8 * mm, right, top - 8 * mm)
        c.restoreState()

    return paint


# ---------------------------------------------------------------------------
# Article pages
# ---------------------------------------------------------------------------

class Parchment:
    """Lays the paper colour over printed pages in Multiply mode.

    Made once per merge; the overlay page is built per page size and reused.
    """

    def __init__(self) -> None:
        self._overlays: dict[tuple[float, float], object] = {}
        self.failed = 0

    def _overlay(self, width: float, height: float):
        key = (round(width, 1), round(height, 1))
        page = self._overlays.get(key)
        if page is None:
            buf = io.BytesIO()
            c = Canvas(buf, pagesize=(width, height))
            c.setBlendMode("Multiply")
            c.setFillColor(PAPER)
            c.rect(0, 0, width, height, stroke=0, fill=1)
            c.showPage()
            c.save()
            page = PdfReader(io.BytesIO(buf.getvalue())).pages[0]
            self._overlays[key] = page
        return page

    def apply(self, page) -> bool:
        try:
            box = page.mediabox
            overlay = self._overlay(float(box.width), float(box.height))
            page.merge_transformed_page(
                overlay, Transformation().translate(float(box.left), float(box.bottom)))
            page.compress_content_streams()
            return True
        except Exception as e:
            self.failed += 1
            if self.failed == 1:
                logger.warning(f"기사 페이지에 종이색을 입히지 못했습니다 (흰 종이로 둠): {type(e).__name__}: {e}")
            return False
