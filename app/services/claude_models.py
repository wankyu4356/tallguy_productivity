"""Which Claude model a run uses, and how that keeps up with new releases.

A model id is a fixed snapshot: there is no "latest" to ask for, and an id
stops working (404) once Anthropic retires it. So the program follows along:

  once a day     the Models API says which versions exist and which are going
                 away, and the public pricing page says what they cost
  a newer one    in the same line (Sonnet, Opus, Haiku) is tried on this
                 program's own requests (model_trial.py). If it passes and
                 costs no more, runs use it from then on
  a retired one  is replaced by the newest of its line even when following is
                 switched off, because the alternative is no clipping at all

The version someone chose stays in .env as it is. What took its place is kept
in state/models.json as steps, old id -> new id, and resolve() walks them.
"""
from __future__ import annotations

import asyncio
import contextvars
import json
import os
import re
import urllib.request
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from app.config import DEFAULT_CLAUDE_MODEL, settings
from app.utils.logging import get_logger

logger = get_logger(__name__)
KST = ZoneInfo("Asia/Seoul")

# Names and prices as of this version of the program, for the time before the
# first look and for a PC that cannot reach the pricing page. Newest first
# within a line. USD per million tokens: input, output, cache read.
_KNOWN = (
    ("claude-sonnet-5-6", "sonnet", "Sonnet 5.6", (2.0, 10.0, 0.10)),
    ("claude-opus-5-6", "opus", "Opus 5.6", (4.0, 20.0, 0.20)),
    ("claude-haiku-5-5", "haiku", "Haiku 5.5", (0.10, 0.50, 0.01)),
    ("claude-fable-5-2", "fable", "Fable 5.2", (8.0, 40.0, 0.20)),
    ("claude-sonnet-5-5", "sonnet", "Sonnet 5.5", (2.0, 10.0, 0.10)),
    ("claude-opus-5-5", "opus", "Opus 5.5", (4.0, 20.0, 0.20)),
    ("claude-sonnet-5", "sonnet", "Sonnet 5", (2.0, 10.0, 0.20)),
    ("claude-opus-5", "opus", "Opus 5", (5.0, 25.0, 0.50)),
    ("claude-sonnet-4-6", "sonnet", "Sonnet 4.6", (3.0, 15.0, 0.30)),
    ("claude-haiku-4-5", "haiku", "Haiku 4.5", (1.0, 5.0, 0.10)),
)
# Gone since before this program kept track of versions. An .env from back then
# may still name one; the default takes its place without asking anyone.
_GONE = ("claude-sonnet-4-5", "claude-sonnet-4", "claude-3-7-sonnet", "claude-3-5-sonnet", "claude-3-sonnet")
_DEFAULT_LINE = next(line for mid, line, _, _ in _KNOWN if mid == DEFAULT_CLAUDE_MODEL)
# The lines the settings page offers, in this order. Any other id can be typed.
LINES = (
    ("sonnet", "추천 · 빠르고 정확해요"),
    ("opus", "가장 꼼꼼해요"),
    ("haiku", "가장 싸고 빨라요 · 분류 품질은 확인 필요"),
)

PRICING_URL = "https://platform.claude.com/docs/en/about-claude/pricing.md"
CHECK_EVERY = timedelta(hours=20)       # under a day, so a daily run always looks
RETRY_AFTER = timedelta(days=7)         # before a version that was turned down is tried again,
RETRY_GONE = timedelta(minutes=10)      # or, with nothing else left to use, again soon
SHOW_SWITCH_FOR = timedelta(days=30)    # how long the settings page offers to go back
MAX_TRIES = 3                           # newer versions to try in one look


@dataclass(frozen=True)
class Model:
    id: str
    name: str                   # display name, without the "Claude"
    line: str = ""              # "sonnet"; "" when it belongs to none
    created: str = ""           # ISO time of release ("" = not known)
    lifecycle: str = "active"   # active | deprecated | retired
    retires: str = ""           # ISO date, once Anthropic has set one


# --- what is remembered between runs -------------------------------------------
#   models   the last list, retired versions included
#   prices   {id: [input, output, cache read]} from the pricing page
#   steps    {old id: {to, at, note}}
#   held     {id in use: {id, why, at}} — the newer version it was not moved to
#   news     lines the next run still has to tell

def file_path() -> Path:
    return Path(settings.STATE_DIR) / "models.json"


def _load() -> dict:
    st = {"checked_at": "", "error": "", "models": [], "prices": {}, "steps": {}, "held": {}, "news": []}
    try:
        saved = json.loads(file_path().read_text(encoding="utf-8"))
        st.update({k: v for k, v in saved.items() if isinstance(v, type(st.get(k)))})
    except (OSError, ValueError, AttributeError):
        pass
    return st


def _save(st: dict) -> None:
    """Write-then-rename: the tray app and an unattended run share this file."""
    path = file_path()
    tmp = path.with_suffix(f".{os.getpid()}.tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, path)
    except OSError as e:            # the next look simply starts over
        logger.warning(f"[모델] 상태를 저장하지 못함: {e}")


def _now() -> datetime:
    return datetime.now(KST)


def _within(stamp: str, span: timedelta) -> bool:
    try:
        return _now() - datetime.fromisoformat(stamp) < span
    except (TypeError, ValueError):
        return False


# --- looking models up -------------------------------------------------------------

def _undated(model: str) -> str:
    """Some ids end in a date, and may be written without it."""
    return re.sub(r"-\d{8}$", "", model)


def _models(st: dict) -> list[Model]:
    out = []
    for m in st["models"]:
        try:
            out.append(Model(**m))
        except TypeError:           # written by another version of the program
            continue
    return out


def _find(st: dict, model: str) -> Model | None:
    """What is known about an id; None when it is neither listed nor built in."""
    for m in _models(st):
        if model in (m.id, _undated(m.id)):
            return m
    for mid, line, label, _ in _KNOWN:
        if mid == _undated(model):
            return Model(model, label, line)
    return None


def _newest_first(st: dict, line: str, after: str = "") -> list[Model]:
    return sorted((m for m in _models(st) if m.line == line and m.lifecycle == "active" and m.created > after),
                  key=lambda m: m.created, reverse=True)


def name(model: str) -> str:
    """The display name of an id, or the id itself when it isn't known."""
    m = _find(_load(), model)
    return m.name if m else model


def price(model: str) -> tuple[float, float, float] | None:
    """(input, output, cache read) in USD per million tokens, or None if unknown."""
    st = _load()
    m = _find(st, model)
    usd = st["prices"].get(m.id if m else model)
    return tuple(usd) if usd else next((p for mid, _, _, p in _KNOWN if mid == _undated(model)), None)


# --- which one to use ----------------------------------------------------------------

def _walk(st: dict, model: str, follow: bool) -> str:
    """Take the recorded steps from `model`: all of them when following new
    versions, otherwise only those that lead away from a retired one."""
    if _undated(model) in _GONE:
        model = DEFAULT_CLAUDE_MODEL
    for _ in st["steps"]:
        m = _find(st, model)
        if model not in st["steps"] or not (follow or (m and m.lifecycle == "retired")):
            break
        model = st["steps"][model]["to"]
    return model


def resolve(model: str) -> str:
    """The id to send for one that was chosen: itself, or what took its place."""
    return _walk(_load(), model, settings.CLAUDE_AUTO_UPDATE)


def active() -> str:
    """The model for classification, and for triage unless that has its own."""
    return resolve(settings.CLAUDE_MODEL or DEFAULT_CLAUDE_MODEL)


def triage() -> str:
    return resolve(settings.RECOMMEND_MODEL) if settings.RECOMMEND_MODEL else active()


def successor(model: str) -> str:
    """`model`, unless it is known to be retired and something took its place."""
    return _walk(_load(), model, False)


def choices() -> list[tuple[str, str, str]]:
    """(id, name, note) for the settings page, one per line: the version in use
    for its own line, for the others the newest one this program shipped with
    or has tried."""
    st, use = _load(), active()
    mine = _find(st, use)
    out = []
    for line, note in LINES:
        if mine and mine.line == line:
            mid = use
        else:
            mid = _walk(st, next(i for i, ln, _, _ in _KNOWN if ln == line), True)
            if _find(st, mid).lifecycle == "retired":       # an old copy of this program
                mid = next((m.id for m in _newest_first(st, line)), mid)
        out.append((mid, name(mid), note))
    return out


# --- the daily look --------------------------------------------------------------------

_lock = asyncio.Lock()
# Set while a new version is being tried: a 404 then says something about that
# version, not about the one in use.
_trying: contextvars.ContextVar[bool] = contextvars.ContextVar("trying_model", default=False)


async def check(force: bool = False) -> dict:
    """Look for new versions and act on what is found, then return status().

    Does nothing when the last look was recent, unless `force`d (which also
    gives a version that was turned down another try). Whatever goes wrong
    here, the model in use stays in use."""
    def due() -> bool:
        return force or not _within(_load()["checked_at"], CHECK_EVERY)

    if settings.ANTHROPIC_API_KEY and due():
        async with _lock:
            if due():                   # else someone looked while this one waited
                try:
                    await _refresh()
                    for chosen in filter(None, dict.fromkeys((settings.CLAUDE_MODEL, settings.RECOMMEND_MODEL))):
                        await _follow(resolve(chosen), again=force)
                except Exception as e:
                    logger.warning(f"[모델] 새 버전 확인 실패 | {type(e).__name__}: {str(e)[:200]}")
                    _save({**_load(), "error": _reason(e)})
    return status()


async def watch(first: float = 20, every: float = 3600) -> None:
    """Runs as long as the app is open. check() decides whether a look is due."""
    await asyncio.sleep(first)          # let the window open first
    while True:
        await check()
        await asyncio.sleep(every)


async def replace_retired(model: str) -> str:
    """What to send instead after a 404 for `model` ("" = nothing fits)."""
    if _trying.get():
        return ""
    async with _lock:
        new = _walk(_load(), model, True)
        if new == model:                # else another call was here first
            try:
                if not _within(_load()["checked_at"], RETRY_GONE):
                    await _refresh()
                await _follow(model)
            except Exception as e:
                logger.warning(f"[모델] {model} 대신 쓸 모델을 찾지 못함 | {type(e).__name__}: {str(e)[:200]}")
            new = _walk(_load(), model, True)
    return new if new != model else ""


def _reason(e: Exception) -> str:
    import anthropic
    if isinstance(e, anthropic.AuthenticationError):
        return "API 키가 올바르지 않아요."
    if isinstance(e, anthropic.APIConnectionError):
        return "인터넷에 연결되지 않았어요."
    return f"오류: {type(e).__name__}"


async def _refresh() -> None:
    """Read the model list and the prices."""
    from app.services import llm_classifier

    def text(v) -> str:
        return v.isoformat() if hasattr(v, "isoformat") else str(v or "")

    models = []
    # The filter goes through extra_query because SDK versions from before it
    # existed don't know it by name.
    async with llm_classifier._get_async_client() as client:
        async for m in client.models.list(
                limit=1000, timeout=30, extra_query={"lifecycle": ["active", "deprecated", "retired"]}):
            models.append(Model(
                m.id, re.sub(r"^Claude\s+", "", getattr(m, "display_name", "") or m.id),
                getattr(m, "line", None) or "", text(getattr(m, "created_at", "")),
                getattr(m, "lifecycle", None) or "active", text(getattr(m, "retires_at", ""))[:10]))
    if not models:
        raise LookupError("empty model list")
    costs = await asyncio.to_thread(_read_prices)

    # Retired versions are on the list as well, so one that is missing is gone.
    listed = {_undated(m.id) for m in models}
    models += [Model(mid, label, line, lifecycle="retired")
               for mid, line, label, _ in _KNOWN if mid not in listed]
    st = _load()
    st["models"] = [asdict(m) for m in models]
    st["prices"].update({m.id: costs[m.name.lower()] for m in models if m.name.lower() in costs})
    st["checked_at"], st["error"] = _now().isoformat(timespec="seconds"), ""
    _save(st)


async def _follow(now: str, again: bool = False) -> None:
    """Take the step from `now` to a newer version, if there is one to take."""
    st = _load()
    cur = _find(st, now)
    gone = bool(cur and cur.lifecycle == "retired")
    line = cur.line or (_DEFAULT_LINE if gone else "") if cur else ""
    if not line:
        return                                  # nothing to say what would be newer
    newer = _newest_first(st, line, after="" if gone else cur.created)
    if not newer:
        if st["held"].pop(now, None):
            _save(st)
        return
    if not (gone or settings.CLAUDE_AUTO_UPDATE):
        _hold(now, newer[0], "")
        return
    held = st["held"].get(now) or {}
    if held.get("id") == newer[0].id and held.get("why") and not again \
            and _within(held.get("at", ""), RETRY_GONE if gone else RETRY_AFTER):
        return

    from app.services import model_trial
    why = ""
    for m in newer[:MAX_TRIES]:
        dearer, note = _costs_more(now, m.id), ""
        problem = dearer
        if gone or not dearer:                  # a retired one is replaced at any price
            token = _trying.set(True)
            try:
                problem, note = await model_trial.run(m.id, compare=not gone)
            finally:
                _trying.reset(token)
        if not problem:
            _step(now, m, " · ".join(filter(None, (note, dearer))), gone)
            return
        logger.warning(f"[모델] {m.name}: 바꾸지 않음 | {problem}")
        why = why or problem
    _hold(now, newer[0], why)


def _step(now: str, m: Model, note: str, gone: bool) -> None:
    st = _load()
    st["steps"][now] = {"to": m.id, "at": _now().isoformat(timespec="seconds"), "note": note}
    st["steps"].pop(m.id, None)                 # it is the one in use now, wherever it once led
    st["held"].pop(now, None)
    st["news"].append(("쓰던 AI 모델이 종료되어 바꿨습니다: " if gone else "AI 모델을 새 버전으로 바꿨습니다: ")
                      + f"{name(now)} → {m.name}" + (f". {note}" if note else ""))
    _save(st)
    logger.info(f"[모델] {st['news'][-1]}")


def _hold(now: str, m: Model, why: str) -> None:
    st = _load()
    if (st["held"].get(now) or {}).get("id") != m.id:       # say so once
        st["news"].append(f"AI 모델 새 버전({m.name})이 나왔" + (f"지만 바꾸지 않았습니다. 이유: {why}" if why else
                                                        "습니다. 설정에서 바꿀 수 있습니다."))
    st["held"][now] = {"id": m.id, "why": why, "at": _now().isoformat(timespec="seconds")}
    _save(st)


def take_news() -> list[str]:
    """What nobody has been told about yet. The next run puts it in its log or
    its report, whichever process the look was made in."""
    st = _load()
    news = st["news"]
    if news:
        _save({**st, "news": []})
    return news


# --- prices --------------------------------------------------------------------------

def _costs_more(old: str, new: str) -> str:
    """Why a typical run would cost more with `new` ("" = it would not)."""
    from app.services import cost_estimate as ce
    a, b = price(old), price(new)
    if not a or not b:
        return "단가를 확인하지 못함"
    t = ce.run_tokens(ce.DEFAULT_CRAWLED, ce.DEFAULT_SELECTED)
    if t.input * b[0] + t.output * b[1] <= t.input * a[0] + t.output * a[1]:
        return ""
    return f"단가가 더 높음 (100만 토큰당 입력 ${b[0]:g} · 출력 ${b[1]:g}, 지금은 ${a[0]:g} · ${a[1]:g})"


def _read_prices() -> dict[str, tuple[float, float, float]]:
    """Prices by lower-case name. The API doesn't give them, so they come from
    the public pricing page; {} when it can't be read."""
    try:
        req = urllib.request.Request(PRICING_URL, headers={"User-Agent": "clipper-price-check/1.0"})
        with urllib.request.urlopen(req, timeout=20) as res:
            return parse_prices(res.read(2_000_000).decode("utf-8", "replace"))
    except Exception as e:
        logger.info(f"[모델] 단가표를 읽지 못함 (알고 있는 단가를 씀) | {type(e).__name__}: {str(e)[:120]}")
        return {}


def parse_prices(page: str) -> dict[str, tuple[float, float, float]]:
    """{lower-case name: (input, output, cache read)} from the page's first table
    with those three columns. A row that doesn't look exactly as expected is
    left out: no price is better than a wrong one."""
    out: dict[str, tuple[float, float, float]] = {}
    cols: tuple[int, ...] | None = None
    for line in page.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")] if line.strip().startswith("|") else []
        if cols is None:
            at = tuple(next((i for i, c in enumerate(cells) if word in c.lower()), -1)
                       for word in ("input", "output", "cache hits"))
            cols = at if min(at) > 0 else None
        elif not cells:
            break                               # end of the table
        else:
            found = [re.match(r"\$(\d+(?:\.\d+)?) / MTok", cells[i]) if i < len(cells) else None for i in cols]
            if all(found):
                usd = tuple(float(m.group(1)) for m in found)
                label = re.sub(r"^Claude\s+", "", cells[0].split(" (")[0]).strip().lower()
                if 0 < usd[2] <= usd[0] <= usd[1]:
                    out.setdefault(label, usd)  # tiered prices list the usual one first
    return out


# --- for the settings page and 환경 점검 ------------------------------------------------

def _day(stamp: str) -> str:
    d = datetime.fromisoformat(stamp)
    return f"{d.month}월 {d.day}일" if d.year == _now().year else f"{d.year}년 {d.month}월 {d.day}일"


def status() -> dict:
    """The model in use and what the last look found, in words for a person.

    kind: ok | info | warn | error. `newer` is a version to offer, `undo` the
    one it was recently switched from."""
    st, use = _load(), active()
    m, held = _find(st, use), st["held"].get(use) or {}
    gone = bool(m and m.lifecycle == "retired")
    newest = next(iter(_newest_first(st, m.line, "" if gone else m.created)), None) if m and m.line else None
    why = held["why"] if newest and held.get("id") == newest.id else ""

    if not st["checked_at"]:
        kind, text = "info", "새 버전은 하루 한 번 확인해요."
    elif m is None:
        kind, text = "error", "Claude 모델 목록에 없는 이름이에요."
    elif gone:
        kind, text = "error", "종료된 모델인데 대신 쓸 모델을 찾지 못했어요."
    elif newest:
        kind, text = "info", f"새 버전({newest.name})이 나왔지만 바꾸지 않았어요." if why else f"새 버전({newest.name})이 나와 있어요."
    elif m.line:
        kind, text = "ok", f"최신 버전이에요 ({_day(st['checked_at'])} 확인)."
    else:
        kind, text = "info", "새 버전을 자동으로 찾을 수 없는 모델이에요."
    if why:
        text += f" 이유: {why}."
    if st["error"]:
        kind = "warn" if kind != "error" else kind
        text += f" 마지막 확인은 실패했어요. {st['error']}"
    if m and m.lifecycle == "deprecated" and m.retires:
        text += f" 이 버전은 {_day(m.retires)}에 종료되고, 그때 새 버전으로 바꿔요."

    undo = None
    came_from = [(s["at"], old, s["note"]) for old, s in st["steps"].items()
                 if s["to"] == use and _within(s["at"], SHOW_SWITCH_FOR)]
    if came_from:
        at, old, note = max(came_from)
        text = f"{_day(at)}에 {name(old)}에서 바꿨어요" + (f" ({note})" if note else "") + f". {text}"
        before = _find(st, old)
        if before and before.lifecycle != "retired":
            undo = {"id": old, "name": before.name}
    return {"id": use, "name": m.name if m else use, "text": text, "kind": kind,
            "newer": {"id": newest.id, "name": newest.name} if newest else None, "undo": undo}
