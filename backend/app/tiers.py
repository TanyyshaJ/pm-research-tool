"""Depth tiers for the free engine: how much each run searches, reads and profiles.

Runs cost no money, so the limits are tokens (free-tier quotas) and runs per day. Token
numbers come from the phase 0 free runs on 11 Dec 2026 (Quick: ~35-38K tokens per industry).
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
    est_tokens: int
    token_budget: int  # hard ceiling: research stops at 90%, the report gets the rest


TIERS: dict[str, Tier] = {
    "quick": Tier("quick", "Quick", "2-4", 6, 8, 2, 15, 3, est_tokens=40_000, token_budget=80_000),
    "standard": Tier("standard", "Standard", "4-8", 8, 12, 3, 30, 4, est_tokens=80_000, token_budget=160_000),
    "deep": Tier("deep", "Deep", "8-15", 10, 16, 4, 50, 5, est_tokens=150_000, token_budget=300_000),
}

STOP_RESEARCH_AT = 0.90  # fraction of the run's token budget
