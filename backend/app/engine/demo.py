"""Demo engine: clearly labelled sample output with no network and no keys (LLM_BACKEND=fake).

It returns the same shapes as the free engine, so the whole product (intake, plan, live run,
checkpoint, report, limits) can be exercised in tests, CI and the hosted demo. It never
claims real facts.
"""

from __future__ import annotations

import asyncio
from typing import Any

from app.schemas import Brief, FindingIn, Source
from app.tiers import Tier

DEMO = "DEMO DATA"


def _src(kind: str) -> list[Source]:
    return [Source(url=f"https://example.com/{kind}", title="Sample source", quote="sample quote")]


class DemoEngine:
    name = "demo"

    def __init__(self, delay: float = 0.0) -> None:
        self.delay = delay
        self.tokens_used = 0
        self.calls: list[str] = []

    async def _tick(self, what: str, tokens: int = 1_500) -> None:
        self.calls.append(what)
        self.tokens_used += tokens
        if self.delay:
            await asyncio.sleep(self.delay)

    async def scout(self, industry: str) -> dict[str, Any]:
        await self._tick("scout")
        return {
            "industry": industry,
            "summary": f"{DEMO}: a sample map of {industry}. Add free API keys for live research.",
            "segments": [f"{industry} platforms", f"{industry} APIs and infrastructure", f"{industry} for SMBs",
                         f"Vertical {industry} solutions", f"{industry} tooling and QA"],
            "buyer_types": ["Product teams", "Engineering leaders", "Operations", "Procurement"],
            "use_cases": ["Automation", "Cost reduction", "New revenue", "Customer experience"],
            "notable_players": [{"name": f"Example{i} Inc", "description": f"{DEMO}: sample player {i}"} for i in range(1, 6)],
            "fallback_model": False,
        }

    async def market_research(self, brief: Brief, tier: Tier, on_progress) -> list[FindingIn]:
        await on_progress("market_research", "Researching the market")
        await self._tick("market_research", 6_000)
        out = [
            FindingIn(claim=f"{DEMO}: sample {k} finding about {brief.industry}.", type=k, sources=_src(k),
                      date_of_fact="2026", confidence=c)
            for k, c in (("market_size", "high"), ("growth_rate", "medium"), ("trend", "low"), ("driver", "medium"))
        ]
        await on_progress("market_research", f"{len(out)} verified findings", findings=len(out))
        return out

    async def discover_competitors(self, brief: Brief, tier: Tier, on_progress) -> list[dict[str, Any]]:
        await on_progress("competitors", "Finding competitors")
        await self._tick("discovery", 4_000)
        named = [{"name": n, "website": "", "kind": "direct", "why": "Named by you", "source_url": ""}
                 for n in brief.known_competitors]
        sample = [
            {"name": f"Example{i} Inc", "website": f"https://example{i}.com",
             "kind": ["direct", "direct", "indirect", "emerging"][i % 4], "star_product": f"Example product {i}",
             "why": f"{DEMO}: sample competitor in {brief.industry}", "source_url": f"https://example.com/list#{i}",
             "quote": "sample quote", "open_source": i == 6, "parent_company": ""}
            for i in range(1, 7)
        ]
        return named + [s for s in sample if s["name"] not in brief.known_competitors]

    async def profile_competitors(self, brief: Brief, competitors: list[dict[str, Any]], tier: Tier, on_progress) -> list[FindingIn]:
        out: list[FindingIn] = []
        for comp in competitors[: tier.max_competitors]:
            name = comp["name"]
            await self._tick(f"profile:{name}", 2_000)
            for field, value in (("star_product", f"{name} Platform"), ("valuation", "$100M"), ("pricing", "per seat")):
                out.append(FindingIn(claim=f"{name} {field.replace('_', ' ')}: {DEMO} {value}", type=field, entity=name,
                                     sources=_src(field), date_of_fact="2026", confidence="medium"))
            await on_progress("competitors", f"{name}: 3 verified facts", findings=3)
        return out

    async def write_report(self, brief: Brief, findings: list[dict[str, Any]], candidates, approved) -> dict[str, Any]:
        from app.engine.modules import competitor_matrix

        await self._tick("report", 5_000)
        cite = "".join(f"[{f['ref']}]" for f in findings[:2])
        return {
            "title": f"{brief.industry}: market and competitor brief ({DEMO})",
            "executive_summary_md": f"## What matters\n\n- {DEMO}: produced by the free demo engine. {cite}\n- Add free API keys to run live research.\n",
            "market_research_md": f"## Market\n\n{DEMO}: sample market section. {cite}\n" if "market_research" in brief.modules else "",
            "competitors_md": f"## Competitive landscape\n\n{DEMO}: sample competitor analysis. {cite}\n" if "competitors" in brief.modules else "",
            "competitor_matrix": competitor_matrix(findings, candidates, approved),
            "open_questions": ["What would a live run find?"],
        }

    async def aclose(self) -> None:
        return None
