"""Sliding-window limiter per provider: requests and tokens per minute and per day.

Calls reserve their estimated tokens before they go out and settle the real count afterwards,
so many parallel agents can share one free key without tripping its limits.
"""

from __future__ import annotations

import asyncio
import time
from collections import deque
from dataclasses import dataclass, field

from app.engine.providers import Limits

MINUTE = 60.0
DAY = 86_400.0


@dataclass
class _Entry:
    at: float
    tokens: int


@dataclass
class Limiter:
    limits: Limits
    clock: callable = time.monotonic  # type: ignore[valid-type]
    _entries: deque[_Entry] = field(default_factory=deque)
    _lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    blocked_until: float = 0.0  # set from a 429's retry-after

    def _window(self, span: float, now: float) -> tuple[int, int]:
        reqs = toks = 0
        for e in self._entries:
            if now - e.at < span:
                reqs += 1
                toks += e.tokens
        return reqs, toks

    def _prune(self, now: float) -> None:
        while self._entries and now - self._entries[0].at >= DAY:
            self._entries.popleft()

    def wait_time(self, tokens: int) -> float | None:
        """Seconds until a call of ``tokens`` fits; None if it can't fit today."""
        now = self.clock()
        self._prune(now)
        if tokens > self.limits.tpm:
            tokens = self.limits.tpm  # one huge call still gets a whole minute to itself
        day_reqs, day_toks = self._window(DAY, now)
        if day_reqs + 1 > self.limits.rpd or day_toks + tokens > self.limits.tpd:
            return None
        wait = max(self.blocked_until - now, 0.0)
        min_reqs, min_toks = self._window(MINUTE, now)
        if min_reqs + 1 > self.limits.rpm or min_toks + tokens > self.limits.tpm:
            # Wait until enough of the last minute's entries age out.
            need_reqs = min_reqs + 1 - self.limits.rpm
            need_toks = min_toks + tokens - self.limits.tpm
            freed_r = freed_t = 0
            for e in self._entries:
                if now - e.at >= MINUTE:
                    continue
                freed_r += 1
                freed_t += e.tokens
                if freed_r >= need_reqs and freed_t >= need_toks:
                    wait = max(wait, e.at + MINUTE - now)
                    break
        return wait

    def reserve(self, tokens: int) -> _Entry:
        entry = _Entry(self.clock(), tokens)
        self._entries.append(entry)
        return entry

    @staticmethod
    def settle(entry: _Entry, actual_tokens: int) -> None:
        entry.tokens = actual_tokens

    def block_for(self, seconds: float) -> None:
        self.blocked_until = max(self.blocked_until, self.clock() + seconds)

    def used_today(self) -> tuple[int, int]:
        return self._window(DAY, self.clock())
