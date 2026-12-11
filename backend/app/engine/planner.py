"""Research Lead, planning half: expands the brief into a task list with a token estimate.

Plain code, not a model call: the modules have fixed recipes. The plan is shown to the user
before the run starts. Runs are free; the estimate is about free-tier quota and time.
"""

from __future__ import annotations

from app.schemas import Brief, Plan, PlanTask
from app.tiers import TIERS


def build_plan(brief: Brief, checkpoint: bool) -> Plan:
    tier = TIERS[brief.depth]
    modules = list(dict.fromkeys(brief.modules))
    tasks: list[PlanTask] = []
    if "market_research" in modules:
        tasks.append(PlanTask(id="mr", module="market_research", kind="research",
                              label=f"Market research: {tier.market_queries} searches, up to {tier.market_pages} sources"))
    if "competitors" in modules:
        tasks.append(PlanTask(id="comp:discover", module="competitors", kind="competitor_discovery",
                              label=f"Find direct, indirect and emerging competitors ({tier.discovery_waves} search waves)"))
        tasks.append(PlanTask(id="comp:profile", module="competitors", kind="competitor_profile",
                              label=f"Profile up to {tier.max_competitors} competitors: star product, valuation, pricing"))
    tasks.append(PlanTask(id="synth", module="summary", kind="synthesis", label="Write the report and summary"))
    share = len([m for m in modules if m in ("market_research", "competitors")]) / 2 or 0.5
    return Plan(
        modules=modules,
        tasks=tasks,
        estimate_tokens=int(tier.est_tokens * share),
        token_budget=tier.token_budget,
        minutes=tier.minutes,
        checkpoint=checkpoint and "competitors" in modules,
    )
