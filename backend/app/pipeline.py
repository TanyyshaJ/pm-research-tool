"""Run lifecycle: research in parallel -> competitor checkpoint -> profiles -> synthesis.

State lives in the database after every stage, so a run survives a worker restart and the
user can close the tab. Agents share state only through findings (the evidence store).
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from sqlalchemy import select

from app.cache import cache_get, cache_put, normalize
from app.db import session_scope
from app.engine.router import BudgetExhausted, Completion, QuotaExhausted
from app.engine.service import make_engine
from app.models import Finding, Report, Run, RunEvent, UsageEntry, utcnow
from app.schemas import Brief, FindingIn
from app.tiers import TIERS

log = logging.getLogger(__name__)


class RunContext:
    def __init__(self, run: Run) -> None:
        self.run_id = run.id
        self.workspace_id = run.workspace_id
        self.brief = Brief.model_validate(run.brief)
        self.tier = TIERS[self.brief.depth]
        self.base_tokens = run.tokens_used or 0  # a resumed run keeps what it already used
        budget = run.token_budget or self.tier.token_budget
        self.engine = make_engine(
            token_budget=max(budget - self.base_tokens, 1_000),
            should_stop=self.cancelled,
            on_usage=self.record_usage,
        )
        self._lock = asyncio.Lock()

    @property
    def tokens_used(self) -> int:
        return self.base_tokens + self.engine.tokens_used

    def record_usage(self, agent: str, lane: str, c: Completion) -> None:
        """One usage row per model call; runs are free, so cost is always 0."""
        with session_scope() as s:
            s.add(UsageEntry(workspace_id=self.workspace_id, run_id=self.run_id, agent=agent[:120], model=lane[:60],
                             input_tokens=c.input_tokens, output_tokens=c.output_tokens, cost_usd=0.0))
            run = s.get(Run, self.run_id)
            if run is not None:
                run.tokens_used = self.tokens_used

    def event(self, kind: str, message: str, **data: Any) -> None:
        with session_scope() as s:
            s.add(RunEvent(run_id=self.run_id, workspace_id=self.workspace_id, kind=kind, message=message, data=data))
            run = s.get(Run, self.run_id)
            if run is not None:
                run.heartbeat_at = utcnow()

    async def progress(self, module: str, message: str, findings: int = 0) -> None:
        async with self._lock:
            with session_scope() as s:
                run = s.get(Run, self.run_id)
                prog = dict(run.progress or {})
                entry = dict(prog.get(module) or {"status": "running", "findings": 0})
                entry["last"] = message
                entry["findings"] = int(entry.get("findings", 0)) + findings
                prog[module] = entry
                run.progress = prog
                run.heartbeat_at = utcnow()
                s.add(RunEvent(run_id=self.run_id, workspace_id=self.workspace_id, kind="progress", message=message, data={"module": module}))

    def set_module_status(self, module: str, status: str) -> None:
        with session_scope() as s:
            run = s.get(Run, self.run_id)
            prog = dict(run.progress or {})
            entry = dict(prog.get(module) or {"findings": 0})
            entry["status"] = status
            prog[module] = entry
            run.progress = prog

    def cancelled(self) -> bool:
        with session_scope() as s:
            return s.get(Run, self.run_id).status == "cancelled"

    def set_run(self, **fields: Any) -> None:
        with session_scope() as s:
            run = s.get(Run, self.run_id)
            if run.status == "cancelled":
                fields.pop("status", None)  # never un-cancel a run
                fields["locked_by"] = None
            for key, value in fields.items():
                setattr(run, key, value)

    def save_findings(self, module: str, items: list[tuple[str, FindingIn]]) -> None:
        with session_scope() as s:
            for agent, f in items:
                s.add(
                    Finding(
                        workspace_id=self.workspace_id,
                        run_id=self.run_id,
                        module=module,
                        claim=f.claim,
                        type=f.type,
                        entity=f.entity,
                        sources=[src.model_dump() | ({"fallback_model": True} if f.fallback_model else {}) for src in f.sources],
                        date_of_fact=f.date_of_fact,
                        confidence=f.confidence,
                        agent=agent + (" [fallback model]" if f.fallback_model else ""),
                    )
                )


async def _research_stage(ctx: RunContext) -> list[dict[str, Any]] | None:
    """Market research and competitor discovery in parallel. Returns candidates (or None)."""
    brief, eng = ctx.brief, ctx.engine
    jobs: dict[str, Any] = {}
    if "market_research" in brief.modules:
        ctx.set_module_status("market_research", "running")
        jobs["market_research"] = eng.market_research(brief, ctx.tier, ctx.progress)
    if "competitors" in brief.modules:
        ctx.set_module_status("competitors", "running")
        jobs["competitors"] = eng.discover_competitors(brief, ctx.tier, ctx.progress)
    results = dict(zip(jobs, await asyncio.gather(*jobs.values(), return_exceptions=True)))
    mr = results.get("market_research")
    if isinstance(mr, BaseException):
        log.error("market research failed: %r", mr)
        ctx.event("error", f"Market research hit a problem: {_explain(mr)}")
    elif mr is not None:
        ctx.save_findings("market_research", [("market_research", f) for f in mr])
    if "market_research" in jobs:
        ctx.set_module_status("market_research", "done")
    comp = results.get("competitors")
    if isinstance(comp, BaseException):
        log.error("competitor discovery failed: %r", comp)
        ctx.event("error", f"Competitor discovery hit a problem: {_explain(comp)}")
        return []
    return comp


PROFILE_TTL_DAYS = 14


async def _profiles_with_cache(ctx: RunContext, chosen: list[dict[str, Any]]) -> list[FindingIn]:
    """Public competitor profiles are shared across workspaces for 14 days (no product data)."""
    out: list[FindingIn] = []
    todo = []
    for comp in chosen:
        cached = cache_get(f"profile:{normalize(comp['name'])}")
        if cached is None:
            todo.append(comp)
            continue
        found = [FindingIn.model_validate(f) for f in cached]
        out.extend(found)
        await ctx.progress("competitors", f"{comp['name']}: {len(found)} facts (from cache)", findings=len(found))
    fresh = await ctx.engine.profile_competitors(ctx.brief, todo, ctx.tier, ctx.progress) if todo else []
    out.extend(fresh)
    for comp in todo:
        mine = [f.model_dump() for f in fresh if f.entity == comp["name"]]
        if len(mine) > 1:  # don't cache a profile that found (almost) nothing
            cache_put(f"profile:{normalize(comp['name'])}", "competitor_profile", mine, PROFILE_TTL_DAYS)
    return out


def _explain(exc: BaseException) -> str:
    if isinstance(exc, QuotaExhausted):
        return "the free model quota is busy right now; try again in a few minutes"
    if isinstance(exc, BudgetExhausted):
        return "the run reached its token budget"
    return str(exc)[:300]


async def execute_run(run_id: str) -> None:
    with session_scope() as s:
        run = s.get(Run, run_id)
        if run is None or run.status == "cancelled":
            return
        ctx = RunContext(run)
        stage, checkpoint = run.stage, run.checkpoint
        approved = list(run.approved_competitors or [])
        candidates = list(run.competitor_candidates or [])
        if run.started_at is None:
            run.started_at = utcnow()
        run.status = "running"
    tier = ctx.tier
    if stage == "researching":
        # Picked up after a worker died mid-research: start the stage again cleanly.
        with session_scope() as s:
            for f in s.scalars(select(Finding).where(Finding.run_id == run_id)).all():
                s.delete(f)
        stage = "planned"
    try:
        if stage == "planned":
            ctx.set_run(stage="researching")
            ctx.event("stage", "Research started")
            found = await _research_stage(ctx)
            if found is not None:
                candidates = found
                ctx.set_run(competitor_candidates=candidates)
                if checkpoint and candidates:
                    ctx.set_run(status="awaiting_approval", stage="awaiting_approval", locked_by=None)
                    ctx.set_module_status("competitors", "awaiting_approval")
                    ctx.event("checkpoint", "Review the competitor list before deep profiles start")
                    return
                approved = [c["name"] for c in candidates[: tier.max_competitors]]
            stage = "profiling"
        if stage == "profiling" and "competitors" in ctx.brief.modules:
            with session_scope() as s:  # a resumed profiling stage starts clean
                for f in s.scalars(
                    select(Finding).where(Finding.run_id == run_id, Finding.module == "competitors")
                ).all():
                    s.delete(f)
            ctx.set_run(stage="profiling", approved_competitors=approved)
            ctx.set_module_status("competitors", "running")
            by_name = {c.get("name"): c for c in candidates}
            chosen = [by_name.get(n) or {"name": n, "website": ""} for n in approved]
            profiles = await _profiles_with_cache(ctx, chosen[: tier.max_competitors])
            ctx.save_findings("competitors", [(f"competitors/{f.entity}", f) for f in profiles])
            ctx.set_module_status("competitors", "done")
        await _synthesis_stage(ctx, approved, candidates)
    except Exception as exc:  # keep the run's state honest for the user
        log.exception("run %s failed", run_id)
        ctx.event("error", f"Run failed: {_explain(exc)}")
        ctx.set_run(status="failed", error=_explain(exc)[:2000], finished_at=utcnow(), locked_by=None)
    finally:
        await ctx.engine.aclose()


async def _synthesis_stage(ctx: RunContext, approved: list[str], candidates: list[dict[str, Any]]) -> None:
    if ctx.cancelled():
        ctx.set_run(finished_at=utcnow())
        ctx.event("stage", "Run cancelled")
        return
    ctx.set_run(status="synthesizing", stage="synthesizing")
    ctx.set_module_status("summary", "running")
    ctx.event("stage", "Writing the report")
    with session_scope() as s:
        rows = s.scalars(select(Finding).where(Finding.run_id == ctx.run_id).order_by(Finding.created_at)).all()
        findings = [
            {
                "ref": f"F{i + 1}",
                "id": r.id,
                "module": r.module,
                "type": r.type,
                "entity": r.entity,
                "claim": r.claim,
                "confidence": r.confidence,
                "date_of_fact": r.date_of_fact,
                "sources": r.sources,
                "fallback_model": any(src.get("fallback_model") for src in (r.sources or [])),
            }
            for i, r in enumerate(rows)
        ]
    refs = {f["ref"]: f["id"] for f in findings}
    if not findings:
        raise RuntimeError("No findings were collected, so there is nothing to report")
    try:
        out = await ctx.engine.write_report(ctx.brief, findings, candidates, approved)
    except BudgetExhausted:
        raise RuntimeError("The run's token budget ran out before the report could be written")
    with session_scope() as s:
        common = {"workspace_id": ctx.workspace_id, "run_id": ctx.run_id}
        s.add(Report(**common, module="summary", title=out.get("title") or ctx.brief.industry,
                     markdown=out.get("executive_summary_md", ""),
                     data={"refs": refs, "open_questions": out.get("open_questions", [])}))
        if "market_research" in ctx.brief.modules:
            s.add(Report(**common, module="market_research", title="Market research",
                         markdown=out.get("market_research_md", ""), data={"refs": refs}))
        if "competitors" in ctx.brief.modules:
            s.add(Report(**common, module="competitors", title="Competitor analysis",
                         markdown=out.get("competitors_md", ""),
                         data={"refs": refs, "matrix": out.get("competitor_matrix", []), "candidates": candidates}))
        run = s.get(Run, ctx.run_id)
        if run.status == "cancelled":
            s.rollback()
            return
        run.status = "done"
        run.stage = "done"
        run.finished_at = utcnow()
        run.locked_by = None
        run.tokens_used = ctx.tokens_used
        run.budget_stopped = ctx.tokens_used >= (run.token_budget or ctx.tier.token_budget) * 0.9
        prog = dict(run.progress or {})
        prog["summary"] = {"status": "done", "findings": len(findings), "last": "Report ready"}
        run.progress = prog
    ctx.event("done", f"Report ready: {len(findings)} findings, {ctx.tokens_used:,} free-tier tokens")
