"""Copy finished clippings to where people pick them up, and keep the archive tidy."""
from __future__ import annotations

import shutil
import time
from pathlib import Path

from app.config import settings
from app.utils.logging import get_logger

logger = get_logger(__name__)

COPY_ATTEMPTS = 3
COPY_WAIT = 5.0


def deliver(files: list[Path], run_date: str) -> Path | None:
    """Copy `files` into DELIVERY_DIR/<run_date>/. Returns that folder, or None
    when no delivery folder is configured. Raises OSError if the copy cannot be
    completed and verified (a network share that is down, a full disk)."""
    if not settings.DELIVERY_DIR:
        return None
    dest = Path(settings.DELIVERY_DIR) / run_date
    last: Exception | None = None
    for attempt in range(1, COPY_ATTEMPTS + 1):
        try:
            dest.mkdir(parents=True, exist_ok=True)
            for src in files:
                target = dest / src.name
                tmp = target.with_name(target.name + ".part")
                shutil.copyfile(src, tmp)           # never expose a half-written file
                if tmp.stat().st_size != src.stat().st_size:
                    raise OSError(f"크기 불일치: {src.name}")
                tmp.replace(target)
            logger.info(f"[전달] {len(files)}개 파일 → {dest}")
            return dest
        except OSError as e:
            last = e
            logger.warning(f"[전달] 복사 실패 ({attempt}/{COPY_ATTEMPTS}) | {e}")
            if attempt < COPY_ATTEMPTS:
                time.sleep(COPY_WAIT)
    raise OSError(f"전달 폴더에 복사하지 못했습니다 ({settings.DELIVERY_DIR}): {last}")


def writable(folder: str) -> bool:
    try:
        p = Path(folder)
        p.mkdir(parents=True, exist_ok=True)
        probe = p / ".write_test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        return True
    except OSError:
        return False


def prune_archive() -> int:
    """Remove archive folders older than ARCHIVE_KEEP_DAYS (0 = keep forever)."""
    days = settings.ARCHIVE_KEEP_DAYS
    root = Path(settings.ARCHIVE_DIR)
    if days <= 0 or not root.exists():
        return 0
    cutoff = time.time() - days * 86400
    removed = 0
    for p in root.iterdir():
        if p.is_dir() and p.stat().st_mtime < cutoff:
            shutil.rmtree(p, ignore_errors=True)
            removed += 1
    return removed
