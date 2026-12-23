"""What Clawd says: the lines of static/js/clawd-lines.js, picked so that none
comes back before the others of its kind have had their turn."""
from __future__ import annotations

import random
import re
from datetime import date, datetime

from app.clawd import art

LONGEST = {"title": 24, "section": 18}
_SLOT = re.compile(r"\{(\w+)\}")


def book() -> dict:
    return art.shared("clawd-lines.js")


class Voice:
    def __init__(self, rng: random.Random | None = None):
        self.rng = rng or random.Random()
        self._decks: dict[str, list[str]] = {}
        self._last = ""

    def pick(self, key: str, **facts) -> str:
        """A line of that kind, filled in; "" when none fits what is known."""
        lines = book()["lines"].get(key, [])
        known = {k: v for k, v in facts.items() if v not in (None, "", 0)}
        fits = [t for t in lines if set(_SLOT.findall(t)) <= set(known)]
        if not fits:
            return ""
        deck = [t for t in self._decks.get(key, []) if t in fits]
        if not deck:
            deck = fits[:]
            self.rng.shuffle(deck)
            if len(deck) > 1 and deck[-1] == self._last:
                deck.reverse()
        self._last = deck.pop()
        self._decks[key] = deck
        return self.fill(self._last, known)

    def line(self, what, **facts) -> str:
        """What an act wants said: "@key", or the words themselves."""
        what = self.rng.choice(what) if isinstance(what, list) else what
        return self.pick(what[1:], **facts) if what.startswith("@") else what

    @staticmethod
    def fill(line: str, facts: dict) -> str:
        def word(m) -> str:
            v = str(facts.get(m.group(1), ""))
            most = LONGEST.get(m.group(1), 40)
            return v if len(v) <= most else v[:most - 1].rstrip() + "…"
        return _SLOT.sub(word, line)


# --- what fits now --------------------------------------------------------------------
def _in(value, start, end) -> bool:
    """Between the two, also over midnight or the turn of the year."""
    return start <= value <= end if start <= end else value >= start or value <= end


def _fitting(now: datetime) -> list[dict]:
    b, out = book(), []
    weekday = str(now.isoweekday() % 7)             # 0 = Sunday, as in JavaScript
    for e in b["calendar"]:
        if "moon" in e:
            fits = any(e["from"] <= (now.date() - date.fromisoformat(d)).days <= e["to"]
                       for d in b["days"][e["moon"]])
        elif "from" in e:
            fits = _in(f"{now:%m-%d}", e["from"], e["to"])
        else:
            fits = True
        if fits and weekday in e.get("days", weekday):
            out.append(e)
    for e in b["clock"]:
        if _in(f"{now:%H:%M}", e["from"], e["to"]) and weekday in e.get("days", weekday):
            out.append(e)
    return out


def topics(now: datetime) -> list[str]:
    """The kinds of lines that fit the date and the hour."""
    return [e["lines"] for e in _fitting(now) if "lines" in e and not e.get("once")]


def right_now(now: datetime) -> str:
    """A kind of line for just this minute (11:11), or ""."""
    return next((e["lines"] for e in _fitting(now) if e.get("once")), "")


def tags(now: datetime) -> set[str]:
    """What acts may be for, besides the work: the season, a holiday, the hour."""
    return {t for e in _fitting(now) for t in e.get("tags", "").split()}
