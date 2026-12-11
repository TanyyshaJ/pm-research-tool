"""Models by role, prices, and depth tiers with hard budgets.

Budgets come from the phase 0 hand-run estimates (about 2K tokens per finding). Re-tune them from
real ``usage_entries`` once phase 1 runs exist.
"""

from __future__ import annotations

from dataclasses import dataclass

# --- Models by role (architecture doc: cheapest model that can do the job) -------------
MODEL_TOP = "claude-opus-5-5"  # synthesis: the step where judgement matters
MODEL_MID = "claude-sonnet-5-5"  # research sub-agents: strong tool use, lower cost
MODEL_FAST = "claude-haiku-5-5"  # scout, page extraction (Source Librarian)

# USD per 1M tokens: input, output, cache read. Cache writes bill at 1.25x input.
PRICES: dict[str, tuple[float, float, float]] = {
    MODEL_TOP: (4.00, 20.00, 0.20),
    MODEL_MID: (2.00, 10.00, 0.10),
    MODEL_FAST: (0.10, 0.50, 0.01),
}
WEB_SEARCH_USD = 10.0 / 1000  # Claude web search tool: $10 per 1,000 searches


def cost_usd(
    model: str,
    input_tokens: int = 0,
    output_tokens: int = 0,
    cache_read: int = 0,
    cache_write: int = 0,
    web_searches: int = 0,
) -> float:
    p_in, p_out, p_cache = PRICES.get(model, PRICES[MODEL_TOP])
    return (
        input_tokens * p_in
        + output_tokens * p_out
        + cache_read * p_cache
        + cache_write * p_in * 1.25
    ) / 1_000_000 + web_searches * WEB_SEARCH_USD


@dataclass(frozen=True)
class Tier:
    name: str
    label: str
    minutes: str
    max_competitors: int
    research_angles: int  # market-research sub-agents
    searches_per_agent: int
    pages_per_agent: int
    budget_usd: float  # hard ceiling: research stops at 90% and synthesis uses the rest
    est_subagent_usd: float  # measured-cost model per research sub-agent


TIERS: dict[str, Tier] = {
    "quick": Tier("quick", "Quick", "5-10", 5, 2, 3, 4, budget_usd=2.00, est_subagent_usd=0.12),
    "standard": Tier(
        "standard", "Standard", "15-25", 12, 4, 4, 6, budget_usd=4.50, est_subagent_usd=0.15
    ),
    "deep": Tier("deep", "Deep", "30-60", 25, 6, 6, 10, budget_usd=12.00, est_subagent_usd=0.22),
}

SCOUT_EST_USD = 0.04
SYNTH_EST_USD = {"quick": 0.20, "standard": 0.40, "deep": 0.80}
STOP_RESEARCH_AT = 0.90  # fraction of the run budget


def web_search_tool(model: str, max_uses: int) -> dict:
    """Dynamic filtering (_20260209) is not available on Haiku, so it gets the basic version."""
    version = "web_search_20250305" if model == MODEL_FAST else "web_search_20260209"
    return {"type": version, "name": "web_search", "max_uses": max_uses}
