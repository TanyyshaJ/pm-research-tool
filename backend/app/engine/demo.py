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

    async def customers(self, brief: Brief, tier: Tier, on_progress, competitors=None) -> list[FindingIn]:
        await on_progress("customers", "Listening to customers")
        await self._tick("customers", 3_000)
        out = [FindingIn(claim=f"{DEMO}: sample {k} about {brief.industry}.", type=k, entity="Example1 Inc" if k == "complaint" else "",
                         sources=_src(k), confidence="medium")
               for k in ("pain", "complaint", "praise", "wish")]
        await on_progress("customers", f"{len(out)} verified quotes and themes", findings=len(out))
        return out

    async def news(self, brief: Brief, tier: Tier, on_progress, competitors=None) -> list[FindingIn]:
        await on_progress("news", "Scanning news")
        await self._tick("news", 2_500)
        out = [FindingIn(claim=f"{DEMO}: Example{i} Inc {k} (sample).", type=k, entity=f"Example{i} Inc",
                         sources=_src(k), date_of_fact=d, confidence="medium")
               for i, (k, d) in enumerate((("funding", "March 2026"), ("launch", "2026-09-01"), ("acquisition", "2025")), 1)]
        await on_progress("news", f"{len(out)} dated events", findings=len(out))
        return out

    async def deep_dive(self, brief: Brief, jobs, tier: Tier, on_progress) -> dict[str, list[FindingIn]]:
        out: dict[str, list[FindingIn]] = {"features": [], "pricing": []}
        feats = ["Call Recording", "Analytics Dashboard", "CRM Integration", "Live Transcription"]
        for n, (comp, want) in enumerate(jobs):
            name = comp["name"]
            await self._tick(f"deep_dive:{name}", 1_500)
            if "features" in want:
                for f in feats[: 2 + n % 3]:
                    out["features"].append(FindingIn(claim=f"{name}: {f}", type="feature", entity=name, sources=_src("feature")))
                await on_progress("features", f"{name}: features", findings=2 + n % 3)
            if "pricing" in want:
                for field, value in (("pricing_model", "per seat"), ("price_point", "Pro: $29 per user per month")):
                    out["pricing"].append(FindingIn(claim=f"{name} {field.replace('_', ' ')}: {DEMO} {value}", type=field,
                                                    entity=name, sources=_src(field)))
                await on_progress("pricing", f"{name}: pricing", findings=2)
        return out

    async def write_report(self, brief: Brief, findings: list[dict[str, Any]], candidates, approved, docs=None) -> dict[str, Any]:
        from app.engine import agents
        from app.engine.modules import competitor_matrix

        await self._tick("report", 5_000)
        cite = "".join(f"[{f['ref']}]" for f in findings[:2])
        mods = brief.modules
        sections = {m: f"## {m.replace('_', ' ').title()}\n\n{DEMO}: sample section. {cite}\n" for m in mods}
        data: dict[str, Any] = {}
        if "competitors" in mods:
            data["competitors"] = {"matrix": competitor_matrix(findings, candidates, approved), "candidates": candidates}
        if "features" in mods:
            data["features"] = {"matrix": agents.feature_matrix(findings)}
        if "pricing" in mods:
            data["pricing"] = {"table": agents.pricing_table(findings, approved)}
        if "news" in mods:
            data["news"] = {"timeline": agents.timeline(findings)}
        if "customers" in mods:
            data["customers"] = {"voices": agents.voice_of_customer(findings)}
        if "opportunities" in mods:
            refs = [f["ref"] for f in findings[:3]]
            data["opportunities"] = {"items": [{"title": f"{DEMO}: sample opportunity", "type": "feature_gap",
                                                "description": "A sample idea.", "why_now": "Sample.", "risks": "Sample.",
                                                "evidence": refs, "doc_refs": len(docs or []), "score": 6, "strength": "moderate",
                                                "fallback_model": False}], "documents_used": [n for n, _ in docs or []]}
            sections["opportunities"] = agents.opportunities_md(data["opportunities"])
        if "fit_check" in mods:
            data["fit_check"] = {"position_md": f"{DEMO}: where {brief.product_name or 'your product'} sits. {cite}",
                                 "positioning_md": "", "strengths": [], "gaps": [], "questions": [],
                                 "passage_sources": [n for n, _ in docs or []], "fallback_model": False}
            sections["fit_check"] = agents.fit_check_md(data["fit_check"])
        return {
            "title": f"{brief.industry}: market research ({DEMO})",
            "summary_md": f"## What matters\n\n- {DEMO}: produced by the free demo engine. {cite}\n- Add free API keys to run live research.\n",
            "sections": sections,
            "data": data,
            "open_questions": ["What would a live run find?"],
        }

    async def aclose(self) -> None:
        return None
