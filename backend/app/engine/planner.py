"""Research Lead, planning half: expands the brief into a task list with a token estimate.

Plain code, not a model call: the agents have fixed recipes. The plan is shown to the user
before the run starts. Runs are free; the estimate is about free-tier quota and time.
"""

from __future__ import annotations

from app.schemas import ALL_MODULES, Brief, Plan, PlanTask
from app.tiers import TIERS, estimate


def resolve_modules(brief: Brief) -> tuple[list[str], list[str]]:
    """The agents a run will use, in order, plus the prerequisites added and why."""
    picked = set(brief.modules)
    added: list[str] = []
    if picked & {"features", "pricing"} and "competitors" not in picked:
        picked.add("competitors")
        added.append("Competitor analysis (Features and Pricing need the competitor list)")
    if "fit_check" in picked and not brief.has_product:
        picked.discard("fit_check")
        added.append("Fit Check skipped: add your product name, URL or a document to use it")
    if picked == {"opportunities"}:
        picked |= {"market_research", "competitors"}
        added.append("Market and Competitors (Opportunities needs evidence to work from)")
    return [m for m in ALL_MODULES if m in picked], added


def build_plan(brief: Brief, checkpoint: bool) -> Plan:
    tier = TIERS[brief.depth]
    modules, added = resolve_modules(brief)
    tasks: list[PlanTask] = []
    if "market_research" in modules:
        tasks.append(PlanTask(id="mr", module="market_research", kind="research",
                              label=f"Market research: {tier.market_queries} searches, up to {tier.market_pages} sources"))
    if "competitors" in modules:
        tasks.append(PlanTask(id="comp:discover", module="competitors", kind="competitor_discovery",
                              label=f"Find direct, indirect and emerging competitors ({tier.discovery_waves} search waves)"))
        tasks.append(PlanTask(id="comp:profile", module="competitors", kind="competitor_profile",
                              label=f"Profile up to {tier.max_competitors} competitors: star product, valuation, pricing"))
    if "customers" in modules:
        tasks.append(PlanTask(id="voc", module="customers", kind="research",
                              label="Voice of customer: pains, praise and complaints from Hacker News, Reddit and reviews"))
    if "news" in modules:
        tasks.append(PlanTask(id="news", module="news", kind="research",
                              label="Last 12 months of funding, acquisitions, launches and partnerships"))
    if "features" in modules:
        tasks.append(PlanTask(id="features", module="features", kind="deep_dive",
                              label=f"Feature matrix across the top {tier.deep_dive_competitors} competitors"))
    if "pricing" in modules:
        tasks.append(PlanTask(id="pricing", module="pricing", kind="deep_dive",
                              label=f"Pricing and packaging of the top {tier.deep_dive_competitors} competitors"))
    if "opportunities" in modules:
        tasks.append(PlanTask(id="opps", module="opportunities", kind="analysis",
                              label="Gaps and opportunities, scored on how much evidence backs each"))
    if "fit_check" in modules:
        tasks.append(PlanTask(id="fit", module="fit_check", kind="analysis",
                              label="Fit Check: where your product sits against the field"))
    tasks.append(PlanTask(id="synth", module="summary", kind="synthesis", label="Write the report and summary"))
    est, budget = estimate(tier, modules)
    return Plan(
        modules=modules,
        added=added,
        tasks=tasks,
        estimate_tokens=est,
        token_budget=budget,
        minutes=tier.minutes,
        checkpoint=checkpoint and "competitors" in modules,
    )
