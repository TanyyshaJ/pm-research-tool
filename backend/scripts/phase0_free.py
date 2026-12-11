"""Phase 0 (v2): run the free engine on the two test industries and report tokens, time, 429s.

Costs nothing. Needs at least one free key: GROQ_API_KEY, GEMINI_API_KEY, OPENROUTER_API_KEY
(optional: CLOUDFLARE_API_TOKEN + CLOUDFLARE_ACCOUNT_ID, SEARXNG_URL). TAVILY_API_KEY is
needed on cloud servers, where DuckDuckGo shows a captcha.

    cd backend
    pip install -e .
    python -m scripts.phase0_free                  # both industries, quick depth
    python -m scripts.phase0_free --industry "Voice AI" --depth standard

Writes JSON and Markdown per industry to ./phase0-free-out/ and prints usage per agent.
"""

from __future__ import annotations

import argparse
import asyncio
import re
import time
from pathlib import Path

import json
from typing import Any

from app.engine import modules
from app.engine.router import Router
from app.schemas import Brief
from app.tiers import TIERS

INDUSTRIES = ["Voice AI agents for customer service", "Test management platforms"]


async def _quiet(*a, **k) -> None:
    return None


async def run(industry: str, depth: str) -> dict[str, Any]:
    """The same modules the app runs, without the database: research, profiles, report."""
    tier, brief = TIERS[depth], Brief(industry=industry, depth=depth)
    router = Router(token_budget=tier.token_budget)
    try:
        market, cands = await asyncio.gather(
            modules.market_research(router, brief, tier, _quiet), modules.discover_competitors(router, brief, tier, _quiet)
        )
        chosen = cands[: tier.max_competitors]
        profiles = await modules.profile_competitors(router, brief, chosen, tier, _quiet)
        rows = [("market_research", f) for f in market] + [("competitors", f) for f in profiles]
        findings = [{"ref": f"F{i}", "module": m, **f.model_dump(), "sources": [s.model_dump() for s in f.sources]}
                    for i, (m, f) in enumerate(rows, 1)]
        report = await modules.write_report(router, brief, findings, cands, [c["name"] for c in chosen])
    finally:
        await router.aclose()
    return {"industry": industry, "depth": depth, "report": report, "findings": findings,
            "candidates": cands, "usage": router.report()}


def dumps(result: dict[str, Any]) -> str:
    return json.dumps(result, indent=2, default=str)


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--industry", action="append")
    ap.add_argument("--depth", default="quick", choices=["quick", "standard", "deep"])
    args = ap.parse_args()
    out = Path("phase0-free-out")
    out.mkdir(exist_ok=True)
    for industry in args.industry or INDUSTRIES:
        started = time.monotonic()
        result = await run(industry, args.depth)
        secs = time.monotonic() - started
        (out / f"{slug(industry)}.json").write_text(dumps(result))
        rep = result["report"]
        table = ["| Company | Type | Star product | Valuation / funding | HQ |", "| --- | --- | --- | --- | --- |"]
        for r in rep["competitor_matrix"]:
            mark = " (fallback model)" if r["fallback_model"] else ""
            table.append(f"| {r['competitor']} | {r['kind']} | {r['star_product']} | {r['valuation']}{mark} | {r['hq']} |")
        md = "\n\n".join([rep["executive_summary_md"], rep["market_research_md"], rep["competitors_md"], "\n".join(table)])
        (out / f"{slug(industry)}.md").write_text(f"# {industry}\n\n{md}\n")
        tot_in = sum(r["input_tokens"] for r in result["usage"])
        tot_out = sum(r["output_tokens"] for r in result["usage"])
        n_find = len(result["findings"])
        n_comp = len(rep["competitor_matrix"])
        print(f"\n== {industry} ({args.depth}) in {secs:.0f}s: {tot_in:,} in + {tot_out:,} out tokens, "
              f"{n_find} verified findings, {n_comp} competitors")
        print(f"{'agent':<12} {'provider:model':<40} {'calls':>5} {'in':>8} {'out':>7} {'429s':>5} {'waited':>7}")
        for r in result["usage"]:
            print(f"{r['agent']:<12} {r['provider']:<40} {r['calls']:>5} {r['input_tokens']:>8,} "
                  f"{r['output_tokens']:>7,} {r['rate_limited']:>5} {r['waited_s']:>6.0f}s")


if __name__ == "__main__":
    asyncio.run(main())
