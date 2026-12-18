"""Token accounting for Claude API calls.

Nothing recorded what a run cost, so there was no way to tell which call was
worth trimming, and nothing stopped a run that had gone wrong from spending
without limit (a failed recommendation step used to mark all ~200 articles as
picked, and every one of them then went through body fetch and classification).
"""
from __future__ import annotations

import contextvars
from dataclasses import dataclass, field

from app.utils.logging import get_logger

logger = get_logger(__name__)

# USD per million tokens: (input, output, cache read). Used only for the
# estimates in logs, reports and the settings page — the bill is whatever
# Anthropic says it is. A five-minute cache write costs 1.25x input and the
# Message Batches API halves everything.
_PRICES = {
    "claude-fable-5-2": (8.0, 40.0, 0.20),
    "claude-opus-5-5": (4.0, 20.0, 0.20),
    "claude-sonnet-5-5": (2.0, 10.0, 0.10),
    "claude-haiku-5-5": (0.10, 0.50, 0.01),
    "claude-opus-5": (5.0, 25.0, 0.50),
    "claude-sonnet-5": (2.0, 10.0, 0.20),
    "claude-sonnet-4-6": (3.0, 15.0, 0.30),
    "claude-haiku-4-5": (1.0, 5.0, 0.10),
}
_CACHE_WRITE, _BATCH = 1.25, 0.5


def price(model: str) -> tuple[float, float, float] | None:
    """(input, output, cache read) in USD per million tokens, or None if unknown."""
    return _PRICES.get(model)


class TokenBudgetExceeded(RuntimeError):
    """The run has used more tokens than LLM_TOKEN_BUDGET allows."""


@dataclass
class Call:
    stage: str
    model: str
    input: int = 0
    output: int = 0
    cache_read: int = 0
    cache_write: int = 0
    batch: bool = False

    @property
    def cost(self) -> float:
        pin, pout, pread = _PRICES.get(self.model, (0.0, 0.0, 0.0))
        usd = (self.input * pin + self.cache_read * pread
               + self.cache_write * pin * _CACHE_WRITE + self.output * pout) / 1e6
        return usd * (_BATCH if self.batch else 1.0)


@dataclass
class UsageTracker:
    budget: int = 0                     # total tokens allowed; 0 = no limit
    calls: list[Call] = field(default_factory=list)

    @property
    def total_tokens(self) -> int:
        return sum(c.input + c.output + c.cache_read + c.cache_write for c in self.calls)

    def check_budget(self) -> None:
        if self.budget and self.total_tokens >= self.budget:
            raise TokenBudgetExceeded(
                f"토큰 상한 초과: {self.total_tokens:,} / {self.budget:,}")

    def record(self, stage: str, model: str, usage, batch: bool = False) -> Call:
        g = lambda name: int(getattr(usage, name, 0) or 0)   # noqa: E731
        call = Call(stage, model, g("input_tokens"), g("output_tokens"),
                    g("cache_read_input_tokens"), g("cache_creation_input_tokens"), batch)
        self.calls.append(call)
        logger.info(
            f"[토큰] {stage} | {model} | 입력 {call.input:,} · 출력 {call.output:,}"
            f" · 캐시읽기 {call.cache_read:,} · 캐시쓰기 {call.cache_write:,}"
            f" | 약 ${call.cost:.4f}{' (배치 50%)' if batch else ''}"
        )
        return call

    def summary(self) -> dict:
        stages: dict[str, dict] = {}
        for c in self.calls:
            s = stages.setdefault(c.stage, {"calls": 0, "input": 0, "output": 0,
                                            "cache_read": 0, "cache_write": 0, "cost_usd": 0.0})
            s["calls"] += 1
            s["input"] += c.input; s["output"] += c.output
            s["cache_read"] += c.cache_read; s["cache_write"] += c.cache_write
            s["cost_usd"] = round(s["cost_usd"] + c.cost, 4)
        return {
            "total_tokens": self.total_tokens,
            "cost_usd_estimate": round(sum(c.cost for c in self.calls), 4),
            "budget": self.budget,
            "stages": stages,
        }


_default = UsageTracker()
_current: contextvars.ContextVar[UsageTracker] = contextvars.ContextVar("llm_usage", default=_default)


def start_run(budget: int = 0) -> UsageTracker:
    """Begin accounting for one clipping run. Tasks spawned afterwards share it."""
    tracker = UsageTracker(budget=budget)
    _current.set(tracker)
    return tracker


def use(t: UsageTracker) -> UsageTracker:
    """Continue an existing run's accounting in this task (the web app runs each
    stage as a separate background task, so the context does not carry over)."""
    _current.set(t)
    return t


def tracker() -> UsageTracker:
    return _current.get()
