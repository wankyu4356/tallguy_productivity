"""Keeps each run's model inputs and outputs, and what a person finally chose.

Every token-saving switch (cheaper triage model, lower effort, shorter bodies)
trades against quality. tools/eval_llm.py replays these files under different
settings and compares the result with the human-confirmed answer, so a saving
is adopted on evidence rather than hope.
"""
from __future__ import annotations

import json
import time
from datetime import datetime
from pathlib import Path

from app.config import settings
from app.models.schemas import ArticleInfo
from app.utils.paths import data_path


def eval_dir() -> Path:
    d = data_path("eval")
    d.mkdir(parents=True, exist_ok=True)
    return d


def save(stage: str, payload: dict) -> Path:
    """Write one record: <timestamp>_<stage>.json."""
    _prune()
    path = eval_dir() / f"{datetime.now():%Y%m%d_%H%M%S_%f}_{stage}.json"
    path.write_text(json.dumps({"stage": stage, "saved_at": datetime.now().isoformat(),
                                **payload}, ensure_ascii=False, indent=1), encoding="utf-8")
    return path


def load(stage: str) -> list[dict]:
    out = []
    for p in sorted(eval_dir().glob(f"*_{stage}.json")):
        try:
            out.append(json.loads(p.read_text(encoding="utf-8")))
        except (OSError, json.JSONDecodeError):
            continue
    return out


def article_infos(rec: dict) -> list[ArticleInfo]:
    """The articles of one record, ready to go through the model again."""
    return [ArticleInfo(id=a["id"], title=a["title"], url="", category="",
                        subcategory=a.get("section", ""), summary=a.get("summary") or "")
            for a in rec["articles"]]


def _prune() -> None:
    cutoff = time.time() - max(1, settings.EVAL_KEEP_DAYS) * 86400
    for p in eval_dir().glob("*.json"):
        try:
            if p.stat().st_mtime < cutoff:
                p.unlink()
        except OSError:
            pass
