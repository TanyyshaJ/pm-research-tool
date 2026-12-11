"""Phase 0 (v2): run the free engine on the two test industries and report tokens, time, 429s.

Costs nothing. Needs at least one free key: GROQ_API_KEY, GEMINI_API_KEY, OPENROUTER_API_KEY
(optional: CLOUDFLARE_API_TOKEN + CLOUDFLARE_ACCOUNT_ID, TAVILY_API_KEY, SEARXNG_URL).

    cd backend
    pip install -e ".[free]"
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

from app.engine.agents import dumps, run

INDUSTRIES = ["Voice AI agents for customer service", "Test management platforms"]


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
        md = "\n\n---\n\n".join(t["markdown"] for t in result["tabs"].values())
        (out / f"{slug(industry)}.md").write_text(f"# {industry}\n\n{md}\n")
        tot_in = sum(r["input_tokens"] for r in result["usage"])
        tot_out = sum(r["output_tokens"] for r in result["usage"])
        n_find = sum(len(t["findings"]) for t in result["tabs"].values())
        n_comp = len(result["tabs"]["competitors"]["data"].get("competitors", []))
        print(f"\n== {industry} ({args.depth}) in {secs:.0f}s: {tot_in:,} in + {tot_out:,} out tokens, "
              f"{n_find} verified findings, {n_comp} competitors")
        print(f"{'agent':<12} {'provider:model':<40} {'calls':>5} {'in':>8} {'out':>7} {'429s':>5} {'waited':>7}")
        for r in result["usage"]:
            print(f"{r['agent']:<12} {r['provider']:<40} {r['calls']:>5} {r['input_tokens']:>8,} "
                  f"{r['output_tokens']:>7,} {r['rate_limited']:>5} {r['waited_s']:>6.0f}s")


if __name__ == "__main__":
    asyncio.run(main())
