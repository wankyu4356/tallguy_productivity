"""What people changed after the model's answer, fed back as short examples.

Every confirmed run leaves two records in the eval store: what the model
proposed and what the person finally kept. The differences are the cheapest
training signal there is — a few lines of prompt instead of a bigger model.
"""
from __future__ import annotations

from app.config import settings
from app.services import eval_store, taxonomy
from app.utils.logging import get_logger

logger = get_logger(__name__)


def placement_to_code(toc: taxonomy.Toc | None = None) -> dict[str, str]:
    """Table-of-contents path (as confirmed in the review page) → code, under
    today's table. A heading that is no longer there (an industry switched
    off on the settings page) maps to nothing, so its edits are skipped."""
    return (toc or taxonomy.current()).placement_to_code()


def _current(rec: dict) -> bool:
    """Made under today's table of contents? Edits made under an earlier one
    (another team's headings, other selection criteria) teach the wrong thing."""
    return rec.get("taxonomy") == taxonomy.VERSION


def _pairs(model_stage: str, label_stage: str, key: str):
    """Yield (model_record, label_record), newest label first.

    A label belongs to the latest model record saved before it that covers the
    same articles. Only records made under the current taxonomy count.
    """
    models = [r for r in eval_store.load(model_stage) if _current(r)]
    for label in reversed([r for r in eval_store.load(label_stage) if _current(r)]):
        ids = set(label.get(key) or [])
        if not ids:
            continue
        for rec in reversed(models):
            if rec.get("saved_at", "") > label.get("saved_at", ""):
                continue
            rec_ids = {a["id"] for a in rec.get("articles", [])}
            if ids <= rec_ids or len(ids & rec_ids) >= max(1, len(ids) // 2):
                yield rec, label
                break


def classification_corrections(limit: int | None = None, toc: taxonomy.Toc | None = None
                               ) -> list[tuple[str, str, str]]:
    """[(title, model_code, human_code)] — most recent first, one per title,
    only where both codes exist in the table of contents in use."""
    limit = settings.LEARN_FROM_EDITS if limit is None else limit
    if limit <= 0:
        return []
    toc = toc or taxonomy.current()
    paths = toc.placement_to_code()
    known = set(toc.codes)
    out: list[tuple[str, str, str]] = []
    seen: set[str] = set()
    try:
        for rec, label in _pairs("classify", "index_final", "placement"):
            titles = {a["id"]: a["title"] for a in rec.get("articles", [])}
            proposed = rec.get("placement", {})
            for aid, path in label["placement"].items():
                human = paths.get(path)
                model = proposed.get(aid)
                title = titles.get(aid)
                if not human or model not in known or not title or human == model or title in seen:
                    continue
                seen.add(title)
                out.append((title, model, human))
                if len(out) >= limit:
                    return out
    except Exception as e:      # advisory only — never fail a run for it
        logger.debug(f"분류 수정 사례 읽기 실패: {e}")
    return out


def selection_corrections(limit: int | None = None) -> tuple[list[str], list[str]]:
    """(titles people added that the model skipped, titles people removed)."""
    limit = settings.LEARN_FROM_EDITS if limit is None else limit
    added: list[str] = []
    removed: list[str] = []
    if limit <= 0:
        return added, removed
    try:
        for rec, label in _pairs("recommend", "select_final", "selected"):
            if rec.get("failed"):
                continue        # a failed batch marks everything picked: no signal
            titles = {a["id"]: a["title"] for a in rec.get("articles", [])}
            picked, kept = set(rec.get("picked", [])), set(label["selected"])
            for aid in kept - picked:
                if titles.get(aid) and titles[aid] not in added and len(added) < limit:
                    added.append(titles[aid])
            for aid in picked - kept:
                if titles.get(aid) and titles[aid] not in removed and len(removed) < limit:
                    removed.append(titles[aid])
            if len(added) >= limit and len(removed) >= limit:
                break
    except Exception as e:
        logger.debug(f"선택 수정 사례 읽기 실패: {e}")
    return added, removed


def classify_examples_block(toc: taxonomy.Toc | None = None) -> str:
    rows = classification_corrections(toc=toc)
    if not rows:
        return ""
    lines = "\n".join(f'- "{t}" → {human} (AI는 {model}로 분류했음)' for t, model, human in rows)
    return ("\n\n## 최근 검수에서 사람이 고친 사례\n"
            "같은 유형의 기사는 아래 판단을 따르세요.\n" + lines)


def recommend_examples_block() -> str:
    added, removed = selection_corrections()
    if not added and not removed:
        return ""
    parts = ["\n\n## 최근 사람이 직접 고친 선택 (같은 유형은 이 판단을 참고)"]
    if added:
        parts.append("AI가 놓쳤지만 사람이 넣은 기사:\n" + "\n".join(f"- {t}" for t in added))
    if removed:
        parts.append("AI가 골랐지만 사람이 뺀 기사:\n" + "\n".join(f"- {t}" for t in removed))
    return "\n".join(parts)
