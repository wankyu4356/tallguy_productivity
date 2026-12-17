"""What people changed after the model's answer, fed back as short examples.

Every confirmed run leaves two records in the eval store: what the model
proposed and what the person finally kept. The differences are the cheapest
training signal there is — a few lines of prompt instead of a bigger model.
"""
from __future__ import annotations

from app.config import settings
from app.services import eval_store
from app.utils.logging import get_logger

logger = get_logger(__name__)

# Table-of-contents path (as confirmed in the review page) → classification code.
PLACEMENT_TO_CODE = {
    "Deal > 경영권 인수 및 매각, 투자 유치": "acquisition_investment",
    "Deal > 투자회수": "exit",
    "Deal > 기타": "deal_etc",
    "Industry > E&F 포트폴리오 관련 산업 업계 동향 > 환경/폐기물": "environment_waste",
    "Industry > E&F 포트폴리오 관련 산업 업계 동향 > 건설/부동산": "construction_realestate",
    "Industry > E&F 포트폴리오 관련 산업 업계 동향 > 바이오/헬스케어": "bio_healthcare",
    "Industry > 기타 주요 산업 관련 업계 동향": "industry_etc",
    "Fundraising, LP 이슈 및 GP 선정": "fundraising",
}


def _pairs(model_stage: str, label_stage: str, key: str):
    """Yield (model_record, label_record), newest label first.

    A label belongs to the latest model record saved before it that covers the
    same articles.
    """
    models = eval_store.load(model_stage)
    for label in reversed(eval_store.load(label_stage)):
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


def classification_corrections(limit: int | None = None) -> list[tuple[str, str, str]]:
    """[(title, model_code, human_code)] — most recent first, one per title."""
    limit = settings.LEARN_FROM_EDITS if limit is None else limit
    if limit <= 0:
        return []
    out: list[tuple[str, str, str]] = []
    seen: set[str] = set()
    try:
        for rec, label in _pairs("classify", "index_final", "placement"):
            titles = {a["id"]: a["title"] for a in rec.get("articles", [])}
            proposed = rec.get("placement", {})
            for aid, path in label["placement"].items():
                human = PLACEMENT_TO_CODE.get(path)
                model = proposed.get(aid)
                title = titles.get(aid)
                if not human or not model or not title or human == model or title in seen:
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


def classify_examples_block() -> str:
    rows = classification_corrections()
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
