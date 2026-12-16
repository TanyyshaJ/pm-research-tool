"""Free web search: SearXNG (self-hosted) if configured, else DuckDuckGo, Tavily for hard queries.

Results are title, url and snippet. Page text comes from ``reader``, not from the search API.
"""

from __future__ import annotations

import asyncio
import os
from dataclasses import dataclass

import httpx


@dataclass
class Hit:
    title: str
    url: str
    snippet: str
    engine: str


async def search(query: str, *, max_results: int = 8, hard: bool = False, news: bool = False) -> list[Hit]:
    """``hard=True`` lets a scarce Tavily credit be used (valuations, market size).
    ``news=True`` asks Tavily for news from the last 12 months (the News agent)."""
    if (hard or news) and os.environ.get("TAVILY_API_KEY"):
        hits = await _tavily(query, max_results, news)
        if hits:
            return hits
    if os.environ.get("SEARXNG_URL"):
        hits = await _searxng(query, max_results)
        if hits:
            return hits
    hits = [h for h in await _ddg(query, max_results) if h.url.startswith("http")]
    if not hits and os.environ.get("TAVILY_API_KEY"):
        # DuckDuckGo often shows cloud servers a captcha; fall back to Tavily's free credits.
        hits = await _tavily(query, max_results, news)
    return hits


async def _searxng(query: str, n: int) -> list[Hit]:
    url = os.environ["SEARXNG_URL"].rstrip("/") + "/search"
    try:
        async with httpx.AsyncClient(timeout=20) as c:
            r = await c.get(url, params={"q": query, "format": "json"})
            r.raise_for_status()
    except httpx.HTTPError:
        return []
    return [
        Hit(x.get("title", ""), x["url"], x.get("content", ""), "searxng")
        for x in r.json().get("results", [])[:n]
        if x.get("url")
    ]


async def _ddg(query: str, n: int) -> list[Hit]:
    try:
        from ddgs import DDGS
    except ImportError:  # optional dependency: pip install -e "backend[free]"
        return []

    def run() -> list[dict]:
        try:
            return list(DDGS().text(query, max_results=n, backend="auto"))
        except Exception:  # rate limits surface as generic exceptions
            return []

    rows = await asyncio.to_thread(run)
    return [Hit(r.get("title", ""), r["href"], r.get("body", ""), "duckduckgo") for r in rows if r.get("href")]


async def _tavily(query: str, n: int, news: bool = False) -> list[Hit]:
    body: dict = {"query": query, "max_results": n}
    if news:
        body |= {"topic": "news", "days": 365}
    try:
        async with httpx.AsyncClient(timeout=30) as c:
            r = await c.post(
                "https://api.tavily.com/search",
                json=body,
                headers={"Authorization": f"Bearer {os.environ['TAVILY_API_KEY']}"},
            )
            r.raise_for_status()
    except httpx.HTTPError:
        return []
    return [Hit(x.get("title", ""), x["url"], x.get("content", ""), "tavily") for x in r.json().get("results", [])]
