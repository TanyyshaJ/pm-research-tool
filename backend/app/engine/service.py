"""Pick the engine a run uses: the free engine (LLM_BACKEND=free) or the demo (fake).

Both expose the same methods, so the pipeline and API don't care which one they talk to.
"""

from __future__ import annotations

from typing import Any, Callable

from app.config import settings
from app.engine import agents, modules
from app.engine.router import Completion, Router
from app.tiers import STOP_RESEARCH_AT


class FreeEngine:
    name = "free"

    def __init__(self, router: Router) -> None:
        self.router = router

    @property
    def tokens_used(self) -> int:
        return self.router.tokens_used

    async def scout(self, industry):
        return await modules.scout(self.router, industry)

    async def market_research(self, brief, tier, on_progress):
        return await modules.market_research(self.router, brief, tier, on_progress)

    async def discover_competitors(self, brief, tier, on_progress):
        return await modules.discover_competitors(self.router, brief, tier, on_progress)

    async def profile_competitors(self, brief, competitors, tier, on_progress):
        return await modules.profile_competitors(self.router, brief, competitors, tier, on_progress)

    async def customers(self, brief, tier, on_progress, competitors=None):
        return await agents.customers(self.router, brief, tier, on_progress, competitors)

    async def news(self, brief, tier, on_progress, competitors=None):
        return await agents.news(self.router, brief, tier, on_progress, competitors)

    async def deep_dive(self, brief, jobs, tier, on_progress):
        return await agents.deep_dive(self.router, brief, jobs, tier, on_progress)

    async def write_report(self, brief, findings, candidates, approved, docs=None):
        return await modules.write_report(self.router, brief, findings, candidates, approved, docs)

    async def aclose(self) -> None:
        await self.router.aclose()


_override: Callable[..., Any] | None = None


def set_engine_factory(factory: Callable[..., Any] | None) -> None:
    """Test hook: make ``make_engine`` return engines from ``factory``."""
    global _override
    _override = factory


def make_engine(
    *,
    token_budget: int | None = None,
    should_stop: Callable[[], bool] | None = None,
    on_usage: Callable[[str, str, Completion], None] | None = None,
):
    if _override is not None:
        return _override()
    if settings.llm_backend == "free":
        return FreeEngine(Router(token_budget=token_budget, stop_research_at=STOP_RESEARCH_AT,
                                 should_stop=should_stop, on_usage=on_usage))
    from app.engine.demo import DemoEngine

    return DemoEngine()
