"""Gather evidence for a question and turn it into verified findings.

gather: search -> read pages in parallel -> keep the passages that match the question.
extract: a fast model lists findings from those passages; any finding whose quote is not found
on its page is dropped, so a model can't invent numbers that aren't in a source.
"""

from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass, field
from typing import Any

import httpx

from app.engine import ranker, reader, search
from app.engine.router import Router

BLOCKED_HOSTS = ("crunchbase.com", "pitchbook.com", "linkedin.com", "g2.com", "capterra.com")


@dataclass
class Evidence:
    url: str
    title: str
    date: str
    passages: list[str]
    page_text: str = field(repr=False, default="")


@dataclass
class Finding:
    claim: str
    url: str
    quote: str
    kind: str = ""
    entity: str = ""
    value: str = ""
    year: str = ""
    confidence: str = "medium"
    fallback_model: bool = False  # written by a closed-weight fallback: show a caution label

    def as_dict(self) -> dict[str, Any]:
        return self.__dict__.copy()


def _allowed(url: str) -> bool:
    return url.startswith("http") and not any(h in url for h in BLOCKED_HOSTS)


async def gather(
    question: str, queries: list[str], *, pages: int = 6, hard: bool = False, seen: set[str] | None = None,
    news: bool = False,
) -> list[Evidence]:
    seen = seen if seen is not None else set()
    results = await asyncio.gather(*(search.search(q, hard=hard, news=news) for q in queries))
    urls: list[str] = []
    # Round-robin across queries, so the page cap doesn't hand every slot to the first query.
    for rank in range(max((len(h) for h in results), default=0)):
        for hits in results:
            if rank < len(hits):
                url = hits[rank].url
                if url not in seen and _allowed(url) and url not in urls:
                    urls.append(url)
    urls = urls[:pages]
    seen.update(urls)
    async with httpx.AsyncClient(timeout=20, follow_redirects=True, headers={"User-Agent": reader.UA}) as c:
        read = await asyncio.gather(*(reader.read(u, c) for u in urls))
    out = []
    for page in read:
        if page is None:
            continue
        top = ranker.top_passages(page.text, question)
        if top:
            out.append(Evidence(page.url, page.title, page.date, top, page.text))
    return out


EXTRACT_SYSTEM = """You extract facts for a product manager's market research.
Use ONLY the numbered sources given. Every finding must copy a short exact quote (5-30 words)
from its source, verbatim. Never estimate or combine numbers yourself. Skip anything vague.
Return JSON: {"findings": [{"claim": "...", "kind": "<kind>", "entity": "<company or ''>",
"value": "<number with unit or ''>", "year": "<year or ''>", "source": <source number>,
"quote": "...", "confidence": "high|medium|low"}]}"""


def _norm(s: str) -> str:
    return re.sub(r"\W+", " ", s.lower()).strip()


async def extract(
    router: Router, *, agent: str, question: str, kinds: str, evidence: list[Evidence], max_findings: int = 12
) -> list[Finding]:
    if not evidence:
        return []
    numbered = []
    for i, ev in enumerate(evidence, 1):
        body = "\n...\n".join(ev.passages)
        numbered.append(f"[{i}] {ev.title} ({ev.url}) {ev.date}\n{body}")
    user = (
        f"Question: {question}\nKinds to use: {kinds}\nAt most {max_findings} findings.\n\n"
        + "\n\n".join(numbered)
    )
    rows = None
    for role, max_tokens in (("fast", 3_000), ("strong", 4_000)):
        comp = await router.complete(
            agent=agent, system=EXTRACT_SYSTEM, user=user, role=role, max_tokens=max_tokens, json_mode=True
        )
        try:
            rows = comp.json().get("findings", [])
        except (ValueError, AttributeError):
            continue  # cut-off or malformed JSON: try once more on the strong model
        if rows:
            break  # an empty list from the fast model gets one more try on the strong model
    if rows is None:
        return []
    out = []
    for row in rows:
        try:
            ev = evidence[int(row.get("source", 0)) - 1]
        except (ValueError, IndexError, TypeError):
            continue
        quote = str(row.get("quote", "")).strip()
        if not quote or _norm(quote) not in _norm(ev.page_text):
            continue  # the quote isn't on the page: drop it
        out.append(
            Finding(
                claim=str(row.get("claim", "")).strip(),
                url=ev.url,
                quote=quote,
                kind=str(row.get("kind", "")),
                entity=str(row.get("entity", "")),
                value=str(row.get("value", "")),
                year=str(row.get("year", "")),
                confidence=str(row.get("confidence", "medium")),
                fallback_model=comp.fallback,
            )
        )
    return out
