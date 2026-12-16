"""Run lifecycle: research in parallel -> competitor checkpoint -> profiles + deep dives -> synthesis.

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
from app.engine.modules import TITLES
from app.models import Document, Finding, Report, Run, RunEvent, UsageEntry, utcnow
from app.schemas import Brief, FindingIn
from app.tiers import TIERS, estimate

log = logging.getLogger(__name__)


class RunContext:
    def __init__(self, run: Run) -> None:
        self.run_id = run.id
        self.workspace_id = run.workspace_id
        self.brief = Brief.model_validate(run.brief)
        self.tier = TIERS[self.brief.depth]
        self.base_tokens = run.tokens_used or 0  # a resumed run keeps what it already used
        budget = run.token_budget or estimate(self.tier, self.brief.modules)[1]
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
    """Agents that need no competitor list run together: Market and competitor discovery (and
    Customers and News when the run has no Competitors agent; otherwise they wait for the list,
    because searching by product name finds far better evidence). Returns competitor candidates
    (or None when Competitors isn't part of the run)."""
    brief, eng = ctx.brief, ctx.engine
    jobs: dict[str, Any] = {}
    if "market_research" in brief.modules:
        jobs["market_research"] = eng.market_research(brief, ctx.tier, ctx.progress)
    if "competitors" in brief.modules:
        jobs["competitors"] = eng.discover_competitors(brief, ctx.tier, ctx.progress)
    elif "customers" in brief.modules:
        jobs["customers"] = eng.customers(brief, ctx.tier, ctx.progress)
    if "news" in brief.modules and "competitors" not in brief.modules:
        jobs["news"] = eng.news(brief, ctx.tier, ctx.progress)
    for mod in jobs:
        ctx.set_module_status(mod, "running")
    results = dict(zip(jobs, await asyncio.gather(*jobs.values(), return_exceptions=True)))
    for mod in ("market_research", "customers", "news"):
        if mod not in results:
            continue
        res = results[mod]
        if isinstance(res, BaseException):
            log.error("%s failed: %r", mod, res)
            ctx.event("error", f"{TITLES.get(mod, mod)} hit a problem: {_explain(res)}")
        else:
            ctx.save_findings(mod, [(mod, f) for f in res])
        ctx.set_module_status(mod, "done")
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


async def _deep_dives_with_cache(ctx: RunContext, chosen: list[dict[str, Any]]) -> dict[str, list[FindingIn]]:
    """Features and Pricing for the top competitors. Public pages only, so results are shared
    across workspaces for 14 days, per competitor and per agent."""
    want_all = {m for m in ("features", "pricing") if m in ctx.brief.modules}
    out: dict[str, list[FindingIn]] = {m: [] for m in want_all}
    if not want_all:
        return out
    jobs = []
    for comp in chosen[: ctx.tier.deep_dive_competitors]:
        todo = set()
        for mod in want_all:
            cached = cache_get(f"{mod}:{normalize(comp['name'])}")
            if cached is None:
                todo.add(mod)
                continue
            found = [FindingIn.model_validate(f) for f in cached]
            out[mod].extend(found)
            await ctx.progress(mod, f"{comp['name']}: {len(found)} {mod} facts (from cache)", findings=len(found))
        if todo:
            jobs.append((comp, todo))
    fresh = await ctx.engine.deep_dive(ctx.brief, jobs, ctx.tier, ctx.progress) if jobs else {}
    for comp, todo in jobs:
        for mod in todo:
            mine = [f for f in fresh.get(mod, []) if f.entity == comp["name"]]
            out[mod].extend(mine)
            if len(mine) > 1:
                cache_put(f"{mod}:{normalize(comp['name'])}", f"competitor_{mod}", [f.model_dump() for f in mine], PROFILE_TTL_DAYS)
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
            deep = [m for m in ("features", "pricing") if m in ctx.brief.modules]
            named = [m for m in ("customers", "news") if m in ctx.brief.modules]
            with session_scope() as s:  # a resumed profiling stage starts clean
                for f in s.scalars(
                    select(Finding).where(Finding.run_id == run_id, Finding.module.in_(["competitors", *deep, *named]))
                ).all():
                    s.delete(f)
            ctx.set_run(stage="profiling", approved_competitors=approved)
            for mod in ["competitors", *deep, *named]:
                ctx.set_module_status(mod, "running")
            by_name = {c.get("name"): c for c in candidates}
            chosen = [by_name.get(n) or {"name": n, "website": ""} for n in approved]
            top = [c["name"] for c in chosen[:6]]
            extra = {"customers": ctx.engine.customers, "news": ctx.engine.news}
            profiles, dives, *named_out = await asyncio.gather(
                _profiles_with_cache(ctx, chosen[: tier.max_competitors]),
                _deep_dives_with_cache(ctx, chosen),
                *(extra[m](ctx.brief, tier, ctx.progress, top) for m in named),
                return_exceptions=True,
            )
            for mod, res in zip(named, named_out):
                if isinstance(res, BaseException):
                    log.error("%s failed: %r", mod, res)
                    ctx.event("error", f"{TITLES.get(mod, mod)} hit a problem: {_explain(res)}")
                else:
                    ctx.save_findings(mod, [(mod, f) for f in res])
                ctx.set_module_status(mod, "done")
            if isinstance(profiles, BaseException):
                raise profiles
            ctx.save_findings("competitors", [(f"competitors/{f.entity}", f) for f in profiles])
            ctx.set_module_status("competitors", "done")
            if isinstance(dives, BaseException):
                log.error("deep dives failed: %r", dives)
                ctx.event("error", f"Features and Pricing hit a problem: {_explain(dives)}")
                dives = {}
            for mod in deep:
                ctx.save_findings(mod, [(f"{mod}/{f.entity}", f) for f in dives.get(mod, [])])
                ctx.set_module_status(mod, "done")
        await _synthesis_stage(ctx, approved, candidates)
    except Exception as exc:  # keep the run's state honest for the user
        log.exception("run %s failed", run_id)
        ctx.event("error", f"Run failed: {_explain(exc)}")
        ctx.set_run(status="failed", error=_explain(exc)[:2000], finished_at=utcnow(), locked_by=None)
    finally:
        await ctx.engine.aclose()


def _load_documents(ctx: RunContext) -> list[tuple[str, str]]:
    """The run's uploaded documents, from this workspace only."""
    ids = list(ctx.brief.document_ids)
    if not ids:
        return []
    with session_scope() as s:
        rows = s.scalars(select(Document).where(Document.workspace_id == ctx.workspace_id, Document.id.in_(ids))).all()
        return [(d.filename, d.text) for d in rows]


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
    docs = _load_documents(ctx)
    for mod in ("opportunities", "fit_check"):
        if mod in ctx.brief.modules:
            ctx.set_module_status(mod, "running")
    try:
        out = await ctx.engine.write_report(ctx.brief, findings, candidates, approved, docs)
    except BudgetExhausted:
        raise RuntimeError("The run's token budget ran out before the report could be written")
    with session_scope() as s:
        common = {"workspace_id": ctx.workspace_id, "run_id": ctx.run_id}
        s.add(Report(**common, module="summary", title=out.get("title") or ctx.brief.industry,
                     markdown=out.get("summary_md", ""),
                     data={"refs": refs, "open_questions": out.get("open_questions", [])}))
        for mod in ctx.brief.modules:
            if mod not in out.get("sections", {}) and mod not in out.get("data", {}):
                continue
            s.add(Report(**common, module=mod, title=TITLES.get(mod, mod),
                         markdown=out.get("sections", {}).get(mod, ""),
                         data={"refs": refs, **out.get("data", {}).get(mod, {})}))
        run = s.get(Run, ctx.run_id)
        if run.status == "cancelled":
            s.rollback()
            return
        run.status = "done"
        run.stage = "done"
        run.finished_at = utcnow()
        run.locked_by = None
        run.tokens_used = ctx.tokens_used
        run.budget_stopped = ctx.tokens_used >= (run.token_budget or 1) * 0.9
        prog = dict(run.progress or {})
        for mod in ("opportunities", "fit_check"):
            if mod in prog:
                prog[mod] = {**prog[mod], "status": "done", "last": "Written"}
        prog["summary"] = {"status": "done", "findings": len(findings), "last": "Report ready"}
        run.progress = prog
    ctx.event("done", f"Report ready: {len(findings)} findings, {ctx.tokens_used:,} free-tier tokens")
