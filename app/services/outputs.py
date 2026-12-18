"""Build the deliverables — merged PDF, DOCX index, ZIP — from a confirmed
table of contents. Shared by the web app and the unattended runner."""
from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from app.models.schemas import ArticleWithContent, ClassifiedOutput
from app.utils.logging import get_logger

logger = get_logger(__name__)

BASENAME = "(더벨) Daily News Clipping"


@dataclass
class Outputs:
    pdf: Path
    docx: Path
    zip: Path

    def files(self) -> list[Path]:
        return [self.pdf, self.docx, self.zip]


def date_label(date_to: datetime | None) -> str:
    return (date_to or datetime.now()).strftime("%Y.%m.%d")


def build_outputs(
    out_dir: Path,
    classification: ClassifiedOutput,
    articles: list[ArticleWithContent],
    date_str: str,
    on_progress: callable | None = None,
    on_step: callable | None = None,
) -> Outputs:
    """Write the three files into out_dir and return their paths."""
    from app.config import settings
    from app.services.docx_generator import generate_docx
    from app.services.packager import create_zip
    from app.services.pdf_merger import merge_pdfs

    say = on_progress or (lambda _m: None)
    step = on_step or (lambda _c, _l: None)
    out_dir.mkdir(parents=True, exist_ok=True)
    out = Outputs(pdf=out_dir / f"{BASENAME} {date_str}.pdf",
                  docx=out_dir / f"{BASENAME} {date_str}.docx",
                  zip=out_dir / f"{BASENAME} {date_str}.zip")

    step(0, "PDF 합본 중")
    say("Step 3/5: PDF 합본 중...")
    t = time.time()
    merge_pdfs(classification, articles, out.pdf, on_progress,
               date_str=date_str, paper=settings.REPORT_PARCHMENT)
    logger.info(f"[산출물] PDF 합본 완료 | elapsed={time.time()-t:.1f}s")

    step(1, "DOCX 목차 생성 중")
    say("Step 4/5: DOCX 목차 생성 중...")
    t = time.time()
    generate_docx(classification, articles, out.docx, date_str, paper=settings.REPORT_PARCHMENT)
    logger.info(f"[산출물] DOCX 생성 완료 | elapsed={time.time()-t:.1f}s")

    step(2, "ZIP 파일 만드는 중")
    say("Step 5/5: ZIP 파일 생성 중...")
    t = time.time()
    create_zip(articles, out.pdf, out.docx, out.zip, date_str)
    logger.info(f"[산출물] ZIP 패키징 완료 | elapsed={time.time()-t:.1f}s")
    step(3, "완료")
    return out
