"""Anthropic Serif for the report, from wherever this computer has it.

Anthropic Serif is Anthropic's own typeface. It is not in the repository or in
the published installer (both are public, so the font files would be
redistributed); without it the report's headings use the bundled Newsreader
(SIL OFL). Whoever has the fonts puts them in one of these places:

  * fonts_local/ or fonts/ beside the app: the .zip as downloaded, or .otf/.ttf files
  * the app's own folder or Downloads: a zip named like Anthropic-Serif*.zip

They are taken in twice. A build puts them inside the executable
(build_exe.py → app/static/fonts/brand/, ignored by git). The running app
keeps its own set in fonts/ beside the executable, where an update to a
published version, which comes without them, does not take them away.

The PDF library embeds TrueType outlines only, so OpenType (CFF) fonts are
converted here.
"""
from __future__ import annotations

import io
import re
import shutil
import zipfile
from pathlib import Path
from typing import Callable, Iterator

from app.utils.paths import app_dir, data_path, is_frozen, resource_path

# (optical size, weight) the report uses → the file name the app looks for
# (app/services/report_fonts.py).
WANTED = {
    ("display", "regular"): "AnthropicSerif-Display-Regular.ttf",
    ("text", "regular"): "AnthropicSerif-Text-Regular.ttf",
    ("text", "medium"): "AnthropicSerif-Text-Medium.ttf",
}
_NAME = re.compile(r"anthropic[ _-]?serif[ _-]?(display|text)[ _-]?"
                   r"(light|regular|medium|semibold|extrabold|bold)(italic)?", re.I)
_ZIP_NAME = re.compile(r"anthropic.*serif.*\.zip$", re.I)
_MAX_FONT_BYTES = 5_000_000


def key_for(name: str) -> tuple[str, str] | None:
    """('display', 'regular') for AnthropicSerif-Display-Regular-Static.otf;
    None for italics, other weights and other fonts."""
    m = _NAME.search(Path(name).name.replace(" ", ""))
    if not m or m.group(3):
        return None
    key = (m.group(1).lower(), m.group(2).lower())
    return key if key in WANTED else None


def _candidates() -> list[Path]:
    files: list[Path] = []
    for place in (app_dir() / "fonts_local", app_dir() / "fonts"):
        if place.is_dir():
            files += sorted(p for p in place.iterdir() if p.suffix.lower() in (".zip", ".otf", ".ttf"))
    for place in (app_dir(), Path.home() / "Downloads"):
        if place.is_dir():
            files += sorted(p for p in place.iterdir() if p.is_file() and _ZIP_NAME.search(p.name))
    return files


def _fonts_in(path: Path) -> Iterator[tuple[tuple[str, str], bytes, str]]:
    """(key, font bytes, where) for each wanted font in a zip or font file.
    Zip members are read in memory, never extracted to disk by their names."""
    if path.suffix.lower() == ".zip":
        with zipfile.ZipFile(path) as z:
            for info in z.infolist():
                key = key_for(info.filename)
                if (key and info.filename.lower().endswith((".otf", ".ttf"))
                        and 0 < info.file_size <= _MAX_FONT_BYTES):
                    yield key, z.read(info), f"{path.name} › {Path(info.filename).name}"
    else:
        key = key_for(path.name)
        if key and path.stat().st_size <= _MAX_FONT_BYTES:
            yield key, path.read_bytes(), path.name


def to_truetype(data: bytes) -> bytes:
    """Return the font with TrueType (quadratic) outlines.

    OpenType/CFF outlines are converted with cu2qu, as in fontTools'
    otf2ttf snippet; a font that already has TrueType outlines is returned as is.
    """
    from fontTools.pens.cu2quPen import Cu2QuPen
    from fontTools.pens.ttGlyphPen import TTGlyphPen
    from fontTools.ttLib import TTFont, newTable

    font = TTFont(io.BytesIO(data))
    if "glyf" in font:
        return data
    if "CFF " not in font:
        raise ValueError("글꼴 윤곽선(CFF/glyf)이 없습니다")
    order = font.getGlyphOrder()
    glyph_set = font.getGlyphSet()
    glyphs = {}
    for name in order:
        pen = TTGlyphPen(glyph_set)
        glyph_set[name].draw(Cu2QuPen(pen, 1.0, reverse_direction=True))
        glyphs[name] = pen.glyph()
    del font["CFF "]
    if "VORG" in font:
        del font["VORG"]
    font["loca"] = newTable("loca")
    glyf = font["glyf"] = newTable("glyf")
    glyf.glyphOrder = order
    glyf.glyphs = glyphs
    glyf.compile(font)
    hmtx = font["hmtx"]
    for name, glyph in glyphs.items():
        if hasattr(glyph, "xMin"):
            hmtx[name] = (hmtx[name][0], glyph.xMin)
    maxp = font["maxp"] = newTable("maxp")
    maxp.tableVersion = 0x00010000
    maxp.maxZones = 1
    maxp.maxTwilightPoints = 0
    maxp.maxStorage = 0
    maxp.maxFunctionDefs = 0
    maxp.maxInstructionDefs = 0
    maxp.maxStackElements = 0
    maxp.maxSizeOfInstructions = 0
    maxp.maxComponentElements = max(
        (len(getattr(g, "components", None) or []) for g in glyphs.values()), default=0)
    maxp.compile(font)
    post = font["post"]
    post.formatType = 2.0
    post.extraNames = []
    post.mapping = {}
    post.glyphOrder = order
    font.sfntVersion = "\x00\x01\x00\x00"
    out = io.BytesIO()
    font.save(out)
    return out.getvalue()


def convert(out: Path, log: Callable[[str], None]) -> list[str]:
    """Put the Anthropic Serif fonts found on this computer into `out`, ready
    for the PDF. Returns the files written."""
    found: dict[tuple[str, str], tuple[bytes, str]] = {}
    for path in _candidates():
        try:
            for key, data, where in _fonts_in(path):
                found.setdefault(key, (data, where))
        except (OSError, zipfile.BadZipFile) as e:
            log(f"{path.name} 을(를) 읽지 못했습니다: {e}")
        if len(found) == len(WANTED):
            break
    written = []
    for key, (data, where) in sorted(found.items()):
        try:
            data = to_truetype(data)
            out.mkdir(parents=True, exist_ok=True)
            part = out / f"{WANTED[key]}.part"
            part.write_bytes(data)
            part.replace(out / WANTED[key])
            written.append(WANTED[key])
        except Exception as e:     # a broken file must not stop a build or a report
            log(f"{where} 변환 실패: {type(e).__name__}: {e}")
    return written


def bundled() -> Path:
    return resource_path("app", "static", "fonts", "brand")


def _complete(folder: Path) -> bool:
    return all((folder / name).is_file() for name in WANTED.values())


def keep(log: Callable[[str], None] = lambda text: None) -> Path:
    """The folder the report takes Anthropic Serif from (it may be empty).
    Fills the app's own set once, from the executable or from this computer."""
    own = data_path("fonts") if is_frozen() else bundled()
    if _complete(own):
        return own
    if _complete(bundled()):
        own.mkdir(parents=True, exist_ok=True)
        for name in WANTED.values():
            shutil.copyfile(bundled() / name, own / name)
        return own
    if written := convert(own, log):
        log(f"Anthropic Serif {len(written)}개를 보고서에 씁니다 ({own})")
    return own
