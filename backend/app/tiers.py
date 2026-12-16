"""Depth tiers for the free engine: how much each run searches, reads and profiles.

Runs cost no money, so the limits are tokens (free-tier quotas) and runs per day. Token
numbers come from the free runs on 11 and 16 Dec 2026 (Quick, Market + Competitors: ~35-38K
tokens per industry). Each extra agent adds its own share, so a run's estimate and hard budget
grow with the agents picked.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Tier:
    name: str
    label: str
    minutes: str
    market_queries: int
    market_pages: int
    discovery_waves: int
    max_competitors: int
    profile_pages: int
    deep_dive_competitors: int  # Features and Pricing look closely at the top N competitors
    voice_queries: int  # Customers: web searches (Hacker News comes on top, free and unmetered)
    news_queries: int
    scale: float  # multiplies the per-agent token estimates below


TIERS: dict[str, Tier] = {
    "quick": Tier("quick", "Quick", "3-6", 6, 8, 2, 15, 3, 6, 3, 3, scale=1.0),
    "standard": Tier("standard", "Standard", "5-10", 8, 12, 3, 30, 4, 10, 4, 4, scale=1.7),
    "deep": Tier("deep", "Deep", "10-20", 10, 16, 4, 50, 5, 15, 5, 5, scale=3.0),
}

# Free-tier tokens per agent for a Quick run (input + output). Features and Pricing share one
# read of each competitor's pages, so running both costs less than the sum.
AGENT_TOKENS = {
    "market_research": 12_000,
    "competitors": 26_000,
    "features": 14_000,
    "pricing": 8_000,
    "customers": 9_000,
    "news": 7_000,
    "opportunities": 5_000,
    "fit_check": 5_000,
}
REPORT_TOKENS = 4_000  # summary, plus ~1,500 per tab the report writer drafts
BUDGET_FACTOR = 2.0  # hard ceiling = 2x the estimate

STOP_RESEARCH_AT = 0.85  # fraction of the run's token budget; the report writer gets the rest


def estimate(tier: Tier, modules: list[str]) -> tuple[int, int]:
    """(estimated tokens, hard token budget) for these agents at this depth."""
    agents = sum(AGENT_TOKENS.get(m, 0) for m in modules)
    if "features" in modules and "pricing" in modules:
        agents -= 4_000
    writing = REPORT_TOKENS + 1_500 * len([m for m in modules if m not in ("opportunities", "fit_check")])
    est = int((agents + writing) * tier.scale)
    return est, int(est * BUDGET_FACTOR)
