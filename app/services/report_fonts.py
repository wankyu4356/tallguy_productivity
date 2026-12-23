"""Typefaces for the report's cover and contents pages.

Latin headings and numbers use Anthropic Serif where this computer has it
(brand_fonts.py), otherwise the bundled Newsreader (SIL Open Font License 1.1,
app/static/fonts/serif). Hangul always uses the bundled Nanum Barun Gothic:
neither serif has Korean letters.
"""
from __future__ import annotations

import threading
from dataclasses import dataclass

from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

from app.services import brand_fonts
from app.utils.logging import get_logger
from app.utils.paths import resource_path

logger = get_logger(__name__)

# role → (brand file, fallback file)
_FILES = {
    "display": ("AnthropicSerif-Display-Regular.ttf", "NewsreaderDisplay-Regular.ttf"),
    "text": ("AnthropicSerif-Text-Regular.ttf", "NewsreaderText-Regular.ttf"),
    "text_medium": ("AnthropicSerif-Text-Medium.ttf", "NewsreaderText-Medium.ttf"),
}


@dataclass(frozen=True)
class ReportFonts:
    display: str        # serif for the cover headline
    text: str           # serif for numbers and small Latin text
    text_medium: str
    sans: str           # Hangul and running text
    sans_bold: str
    serif_name: str     # "Anthropic Serif" or "Newsreader", for the log and tests


_lock = threading.Lock()
_loaded: ReportFonts | None = None


def _register(name: str, path) -> bool:
    if name in pdfmetrics.getRegisteredFontNames():
        return True
    try:
        pdfmetrics.registerFont(TTFont(name, str(path)))
        return True
    except Exception as e:
        logger.warning(f"보고서 글꼴을 읽지 못했습니다 ({path.name}): {type(e).__name__}: {e}")
        return False


def _load() -> ReportFonts:
    from app.services.pdf_merger import _register_fonts   # pdf_merger imports the cover module

    sans, sans_bold = _register_fonts()
    try:
        brand_dir = brand_fonts.keep(logger.info)
    except Exception as e:      # a nicety: the report goes on without it
        logger.warning(f"Anthropic Serif를 준비하지 못했습니다: {type(e).__name__}: {e}")
        brand_dir = brand_fonts.bundled()
    serif_dir = resource_path("app", "static", "fonts", "serif")
    use_brand = (brand_dir / _FILES["display"][0]).exists()
    chosen: dict[str, str] = {}
    for role, (brand_file, fallback_file) in _FILES.items():
        candidates = []
        if use_brand:
            candidates.append((brand_file[:-4], brand_dir / brand_file))
        candidates.append((fallback_file[:-4], serif_dir / fallback_file))
        for name, path in candidates:
            if path.exists() and _register(name, path):
                chosen[role] = name
                break
        else:
            chosen[role] = sans_bold if role == "display" else sans
    serif_name = "Anthropic Serif" if chosen["display"].startswith("AnthropicSerif") else "Newsreader"
    logger.info(f"보고서 글꼴: {serif_name} + {sans}")
    return ReportFonts(chosen["display"], chosen["text"], chosen["text_medium"],
                       sans, sans_bold, serif_name)


def get() -> ReportFonts:
    global _loaded
    with _lock:
        if _loaded is None:
            _loaded = _load()
        return _loaded


def reset() -> None:
    """Forget the choice (tests that add or remove font files)."""
    global _loaded
    with _lock:
        _loaded = None
