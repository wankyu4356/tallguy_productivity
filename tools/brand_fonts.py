#!/usr/bin/env python3
"""Put Anthropic Serif inside the build, so the exe is the only file to hand out.

Anthropic Serif is Anthropic's own typeface. It is not in this repository —
the repository is public, so the font files would be redistributed — and
without it the report's headings use the bundled Newsreader (SIL OFL).

To build an exe that carries it, leave the fonts where this script looks and
run 빌드.bat as usual (build_exe.py calls this before PyInstaller):

  * fonts_local/ in the project folder: the .zip as downloaded, or .otf/.ttf files
  * the project folder or your Downloads folder: a zip named like Anthropic-Serif*.zip

The PDF library embeds TrueType outlines only, so OpenType (CFF) fonts are
converted here into app/static/fonts/brand/ (ignored by git). PyInstaller
bundles that folder with the rest of app/static.

Usage:  python tools/brand_fonts.py [font file or folder ...]
"""
from __future__ import annotations

import io
import re
import sys
import zipfile
from pathlib import Path
from typing import Callable, Iterator

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "app" / "static" / "fonts" / "brand"
LOCAL = ROOT / "fonts_local"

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


def _candidates(extra: list[Path]) -> list[Path]:
    files: list[Path] = []
    for place in extra:
        if place.is_file():
            files.append(place)
        elif place.is_dir():
            files += sorted(p for p in place.iterdir() if p.suffix.lower() in (".zip", ".otf", ".ttf"))
    if LOCAL.is_dir():
        files += sorted(p for p in LOCAL.iterdir() if p.suffix.lower() in (".zip", ".otf", ".ttf"))
    for place in (ROOT, Path.home() / "Downloads"):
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


def prepare(sources: list[Path] | None = None, out: Path = OUT,
            log: Callable[[str], None] = print) -> list[str]:
    """Convert the Anthropic Serif fonts found into `out`; returns the files written."""
    found: dict[tuple[str, str], tuple[bytes, str]] = {}
    for path in _candidates(list(sources or [])):
        try:
            for key, data, where in _fonts_in(path):
                found.setdefault(key, (data, where))
        except (OSError, zipfile.BadZipFile) as e:
            log(f"  [폰트] {path.name} 을(를) 읽지 못했습니다: {e}")
        if len(found) == len(WANTED):
            break
    if not found:
        if any((out / name).exists() for name in WANTED.values()):
            log("  [폰트] 새 폰트 파일이 없어 전에 넣어 둔 Anthropic Serif를 그대로 씁니다.")
        else:
            log("  [폰트] Anthropic Serif를 찾지 못했습니다. 보고서 제목은 Newsreader로 나옵니다.")
            log("         폰트 zip을 fonts_local 폴더(또는 다운로드 폴더)에 두고 다시 빌드하면 exe에 들어갑니다.")
        return []
    out.mkdir(parents=True, exist_ok=True)
    written = []
    for key, (data, where) in sorted(found.items()):
        target = out / WANTED[key]
        try:
            target.write_bytes(to_truetype(data))
            written.append(target.name)
        except Exception as e:     # a broken file must not stop the build
            log(f"  [폰트] {where} 변환 실패: {type(e).__name__}: {e}")
    missing = [name for key, name in WANTED.items() if key not in found]
    log(f"  [폰트] Anthropic Serif {len(written)}개를 exe에 넣습니다"
        + (f" (못 찾음: {', '.join(missing)})" if missing else "") + ".")
    return written


if __name__ == "__main__":
    prepare([Path(arg) for arg in sys.argv[1:]])
