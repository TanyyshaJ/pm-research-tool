"""Read a web page as clean text without any model: httpx + trafilatura (selectolax fallback)."""

from __future__ import annotations

from dataclasses import dataclass

import httpx

UA = "Mozilla/5.0 (compatible; PMResearchTool/0.2; +https://github.com/TanyyshaJ/pm-research-tool)"
MAX_BYTES = 3_000_000


@dataclass
class Page:
    url: str
    title: str
    text: str
    date: str = ""


async def read(url: str, client: httpx.AsyncClient | None = None) -> Page | None:
    own = client is None
    client = client or httpx.AsyncClient(timeout=20, follow_redirects=True, headers={"User-Agent": UA})
    try:
        r = await client.get(url)
        if r.status_code >= 400 or "html" not in r.headers.get("content-type", "html"):
            return None
        html = r.text[:MAX_BYTES]
    except httpx.HTTPError:
        return None
    finally:
        if own:
            await client.aclose()
    return extract(url, html)


def extract(url: str, html: str) -> Page | None:
    title, text, date = "", "", ""
    try:
        import trafilatura

        doc = trafilatura.bare_extraction(html, url=url, include_comments=False, with_metadata=True)
        if doc:
            get = doc.get if isinstance(doc, dict) else lambda k: getattr(doc, k, None)
            text = get("text") or ""
            title = get("title") or ""
            date = get("date") or ""
    except ImportError:
        pass
    if not text:
        from selectolax.lexbor import LexborHTMLParser

        tree = LexborHTMLParser(html)
        for tag in tree.css("script, style, nav, footer, header, noscript"):
            tag.decompose()
        node = tree.css_first("title")
        title = title or (node.text(strip=True) if node else "")
        body = tree.body
        text = body.text(separator="\n", strip=True) if body else ""
    text = "\n".join(line.strip() for line in text.splitlines() if line.strip())
    return Page(url, title, text, date) if len(text) > 200 else None
