"""Phase 0 agents on the free engine: Market Research and Competitor Analysis, run in parallel.

Deliberately small. They prove the free stack can produce cited findings within free limits;
phase 1 ports them into the real pipeline and adds the other tabs.
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, field
from typing import Any

from app.engine.evidence import Finding, _norm, extract, gather
from app.engine.router import QuotaExhausted, Router

CAUTION = (
    "> Caution: parts of this tab were written by a fallback model (Gemini, not open-weight). "
    "Check the marked findings against their sources before relying on them."
)


@dataclass
class Depth:
    market_queries: int = 6
    market_pages: int = 8
    discovery_waves: int = 2
    max_competitors: int = 15
    profile_pages: int = 3


DEPTHS = {"quick": Depth(), "standard": Depth(8, 12, 3, 30, 4), "deep": Depth(10, 16, 4, 50, 5)}


@dataclass
class TabResult:
    tab: str
    markdown: str
    findings: list[Finding]
    data: dict[str, Any] = field(default_factory=dict)

    @property
    def uses_fallback(self) -> bool:
        return any(f.fallback_model for f in self.findings)


def _cite(findings: list[Finding]) -> str:
    lines = []
    for i, f in enumerate(findings, 1):
        mark = " [fallback model]" if f.fallback_model else ""
        lines.append(f"F{i}. {f.claim} ({f.value} {f.year}) source: {f.url}{mark}")
    return "\n".join(lines)


WRITE_SYSTEM = """You write one tab of a product manager's research report in Markdown.
Use only the numbered findings. Cite findings inline like [F3]. When findings disagree, show the
range and say so. Never invent a number. Be concise: headings, short paragraphs, tables."""


async def market_research(router: Router, industry: str, depth: Depth) -> TabResult:
    agent = "market"
    plan = await router.complete(
        agent=agent,
        system="You plan web searches for market research. Return JSON {\"queries\": [..]}.",
        user=(
            f"Industry: {industry}\nWrite {depth.market_queries} search queries that find: market size "
            "(TAM) with year, CAGR/growth forecasts, growth drivers, key segments, regional split, "
            "regulation, and recent trends. Include analyst report press releases."
        ),
        role="fast",
        max_tokens=600,
        json_mode=True,
    )
    try:
        queries = [str(q) for q in plan.json().get("queries", [])][: depth.market_queries]
    except (ValueError, AttributeError):
        queries = []
    queries = queries or [f"{industry} market size", f"{industry} market CAGR forecast", f"{industry} trends"]
    question = f"{industry} market size, growth rate, drivers, segments, regions, regulation, trends"
    evidence = await gather(question, queries, pages=depth.market_pages, hard=True)
    findings = await extract(
        router,
        agent=agent,
        question=question,
        kinds="market_size, growth_rate, driver, segment, region, regulation, trend",
        evidence=evidence,
        max_findings=20,
    )
    if len(findings) < 3:
        return TabResult(
            "market",
            f"## Market\n\nNot enough sourced evidence was found for {industry} in this run "
            f"({len(findings)} verified findings). Try a broader industry name or a deeper run.",
            findings,
        )
    md = await router.complete(
        agent=agent,
        system=WRITE_SYSTEM,
        user=(
            f"Tab: Market for '{industry}'. Sections: Market size (table of estimates: source, year, "
            "value, CAGR), Growth drivers, Segments and regions, Regulation, 24-month outlook.\n\n"
            + _cite(findings)
        ),
        max_tokens=1_800,
    )
    result = TabResult("market", md.text, findings)
    if result.uses_fallback or md.fallback:
        result.markdown = CAUTION + "\n\n" + result.markdown
    return result


DISCOVER_SYSTEM = """You list companies competing in an industry, from the given sources only.
Return JSON {"competitors": [{"name": "...", "kind": "direct|indirect|substitute",
"star_product": "...", "why": "<one line>"}]}. Direct = same product for same buyer; indirect =
different product solving the same need; substitute = a non-product alternative or adjacent
platform. No duplicates."""

PROFILE_SYSTEM = """You profile one company for a PM, using only the numbered sources.
Return JSON {"star_product": "...", "valuation": "<latest reported valuation or market cap with
currency, or ''>", "valuation_date": "...", "total_funding": "...", "last_round": "...",
"hq": "...", "founded": "...", "pricing_model": "...", "positioning": "<one line>",
"source": <source number for the valuation or funding>, "quote": "<exact quote supporting it>"}.
Leave a field '' if no source states it. Never guess a valuation."""


async def competitors(router: Router, industry: str, depth: Depth) -> TabResult:
    agent = "competitors"
    seen: set[str] = set()
    found: dict[str, dict[str, str]] = {}
    wave_queries = [
        [f"top {industry} companies", f"{industry} startups", f"best {industry} platforms"],
        [f"{industry} alternatives", f"{industry} vendors comparison", f"{industry} market leaders key players"],
        [f"{industry} new startups funding", f"{industry} open source tools", f"{industry} enterprise vendors"],
        [f"{industry} niche players", f"{industry} market map", f"{industry} landscape"],
    ]
    for wave in wave_queries[: depth.discovery_waves]:
        evidence = await gather(f"{industry} companies competitors products", wave, pages=6, seen=seen)
        if not evidence:
            continue
        sources = "\n\n".join(
            f"[{i}] {e.title} ({e.url})\n" + "\n...\n".join(e.passages) for i, e in enumerate(evidence, 1)
        )
        comp = await router.complete(
            agent=agent,
            system=DISCOVER_SYSTEM,
            user=f"Industry: {industry}\nAlready found: {', '.join(found) or 'none'}\n\n{sources}",
            role="fast",
            max_tokens=2_000,
            json_mode=True,
        )
        try:
            rows = comp.json().get("competitors", [])
        except (ValueError, AttributeError):
            rows = []
        new = 0
        for r in rows:
            name = str(r.get("name", "")).strip()
            if name and name.lower() not in {n.lower() for n in found}:
                found[name] = {k: str(r.get(k, "")) for k in ("kind", "star_product", "why")}
                found[name]["fallback_model"] = str(comp.fallback)
                new += 1
        # Stop the waves once one adds fewer than 10% new names.
        if found and new < max(1, len(found) // 10):
            break
    names = list(found)[: depth.max_competitors]

    async def profile(name: str) -> tuple[str, dict[str, Any]]:
        ev = await gather(
            f"{name} valuation funding product pricing",
            [f"{name} valuation funding round", f"{name} {industry} product pricing"],
            pages=depth.profile_pages,
            hard=True,
        )
        if not ev:
            return name, {}
        sources = "\n\n".join(f"[{i}] {e.title} ({e.url})\n" + "\n...\n".join(e.passages) for i, e in enumerate(ev, 1))
        try:
            comp = await router.complete(
                agent=agent, system=PROFILE_SYSTEM, user=f"Company: {name}\n\n{sources}", role="fast",
                max_tokens=700, json_mode=True,
            )
        except QuotaExhausted:
            return name, {}  # keep the company in the list without a profile
        try:
            data = comp.json()
        except ValueError:
            return name, {}
        try:
            src = ev[int(data.get("source", 0)) - 1]
            quote = str(data.get("quote", ""))
            # A valuation counts only if its quote is really on the cited page.
            ok = bool(quote) and _norm(quote) in _norm(src.page_text)
            data["source_url"] = src.url if ok else ""
        except (ValueError, IndexError, TypeError):
            ok = False
            data["source_url"] = ""
        if not ok:
            data["valuation"] = data["valuation_date"] = data["total_funding"] = ""
        data["fallback_model"] = comp.fallback
        return name, data

    profiles = dict(await asyncio.gather(*(profile(n) for n in names)))
    table = ["| Company | Type | Star product | Valuation / funding | Source |", "| --- | --- | --- | --- | --- |"]
    findings: list[Finding] = []
    for n in names:
        base, p = found[n], profiles.get(n, {})
        val = p.get("valuation") or p.get("total_funding") or "not found"
        when = p.get("valuation_date") or ""
        mark = " (fallback model)" if p.get("fallback_model") or base.get("fallback_model") == "True" else ""
        src = p.get("source_url") or ""
        table.append(
            f"| {n} | {base['kind']} | {p.get('star_product') or base['star_product']} | {val} {when}{mark} | "
            + (f"[link]({src})" if src else "") + " |"
        )
        if src and p.get("quote"):
            findings.append(Finding(f"{n}: {val} {when}".strip(), src, p["quote"], "valuation", n, val, when,
                                    fallback_model=bool(p.get("fallback_model"))))
    md = f"## Competitors in {industry}\n\n{len(names)} companies found.\n\n" + "\n".join(table)
    result = TabResult("competitors", md, findings, {"competitors": [{"name": n, **found[n], **profiles.get(n, {})} for n in names]})
    if result.uses_fallback or "(fallback model)" in md:
        result.markdown = CAUTION + "\n\n" + result.markdown
    return result


async def run(industry: str, depth: str = "quick", router: Router | None = None) -> dict[str, Any]:
    router = router or Router()
    d = DEPTHS[depth]
    try:
        market, comp = await asyncio.gather(market_research(router, industry, d), competitors(router, industry, d))
    finally:
        await router.aclose()
    return {
        "industry": industry,
        "depth": depth,
        "tabs": {
            t.tab: {"markdown": t.markdown, "findings": [f.as_dict() for f in t.findings], "data": t.data}
            for t in (market, comp)
        },
        "usage": router.report(),
    }


def dumps(result: dict[str, Any]) -> str:
    return json.dumps(result, indent=2, default=str)
