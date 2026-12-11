"""Pick the few passages of a page that answer a question (BM25, no model, no dependencies).

This is what keeps runs inside free limits: a model sees ~1,500 tokens per page instead of the
whole page.
"""

from __future__ import annotations

import math
import re
from collections import Counter

_WORD = re.compile(r"[a-z0-9$%.]+")
_STOP = set("the a an and or of to in on for with by is are was were be as at from that this it its".split())


def _tokens(text: str) -> list[str]:
    return [w.strip(".") for w in _WORD.findall(text.lower()) if w not in _STOP and w.strip(".")]


def passages(text: str, size: int = 700) -> list[str]:
    """Split into ~size-character passages on paragraph boundaries."""
    out, cur = [], ""
    for para in text.split("\n"):
        if len(cur) + len(para) > size and cur:
            out.append(cur.strip())
            cur = ""
        cur += para + "\n"
    if cur.strip():
        out.append(cur.strip())
    return out


def top_passages(text: str, query: str, k: int = 4, budget_chars: int = 6_000) -> list[str]:
    chunks = passages(text)
    if not chunks:
        return []
    docs = [_tokens(c) for c in chunks]
    q = set(_tokens(query))
    n = len(docs)
    avg = sum(len(d) for d in docs) / n or 1
    df = Counter(t for d in docs for t in set(d))
    scores = []
    for i, d in enumerate(docs):
        tf = Counter(d)
        s = 0.0
        for t in q:
            if t not in tf:
                continue
            idf = math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5))
            s += idf * tf[t] * 2.2 / (tf[t] + 1.2 * (0.25 + 0.75 * len(d) / avg))
        # Numbers matter in market research: a small boost for passages with figures.
        if re.search(r"\$\s?\d|\d+(\.\d+)?\s?(%|billion|million|bn|m\b)", chunks[i], re.I):
            s *= 1.15
        scores.append((s, i))
    picked, used = [], 0
    for s, i in sorted(scores, reverse=True)[:k]:
        if s <= 0 or used + len(chunks[i]) > budget_chars:
            continue
        picked.append((i, chunks[i]))
        used += len(chunks[i])
    return [c for _, c in sorted(picked)]  # keep page order
