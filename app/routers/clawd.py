"""Clawd as the settings page and the pages' own Clawd see him: whether he
comes out on the desktop, how big he is, what he wears; and calling him out."""
from __future__ import annotations

import asyncio
from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.clawd import art, companion, prefs

router = APIRouter(prefix="/api/clawd")

SHOWN = ("desktop", "size", "quiet", "hat", "wear")


def _view(p: dict) -> dict:
    him = companion.current()
    return {"ok": True, "possible": companion.possible() and him is not None, "out": bool(him and him.out()),
            **{k: p[k] for k in SHOWN}}


@router.get("")
async def look():
    return await asyncio.to_thread(lambda: _view(prefs.load()))


class Changes(BaseModel):
    desktop: bool | None = None
    size: Literal["s", "m", "l"] | None = None
    quiet: bool | None = None
    hat: str | None = None              # "" takes it off
    wear: str | None = None
    secret: str | None = Field(None, pattern=r"^[a-z]{2,16}$")     # one more was found (clawd-eggs.js)


@router.post("")
async def change(body: Changes):
    news = body.model_dump(exclude_none=True)
    secret = news.pop("secret", "")
    for key, known in (("hat", art.art()["hats"]), ("wear", art.art()["wear"])):
        if key in news:
            news[key] = news[key] if news[key] in known else None

    def do() -> dict:
        if secret:
            known = prefs.load()["secrets"]
            news["secrets"] = known if secret in known else [*known, secret]
        p = prefs.save(**news)
        if companion.current() and set(news) & set(SHOWN):
            companion.current().changed()
        return _view(p)
    return await asyncio.to_thread(do)


class Call(BaseModel):
    home: bool = False


@router.post("/call")
async def call(body: Call):
    """Out onto the desktop with him, or home again."""
    him = companion.current()
    if not (him and companion.possible()):
        return {"ok": False, "message": "바탕화면의 Clawd는 Windows에서만 나와요."}

    def do() -> dict:
        if body.home:
            him.send_home()
        elif not him.call():
            return {"ok": False, "message": "Clawd가 나오지 못했어요. 잠시 뒤에 다시 불러 주세요."}
        return {**_view(prefs.load()), "out": not body.home}
    return await asyncio.to_thread(do)
