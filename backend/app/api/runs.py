from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import PlainTextResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.cache import cache_get, cache_put, normalize
from app.config import settings
from app.engine.planner import build_plan
from app.engine.router import BudgetExhausted, NoProviders, QuotaExhausted
from app.engine.scout_options import to_options
from app.engine.service import make_engine
from app.db import get_session
from app.export import run_markdown
from app.models import Document, Finding, Report, Run, RunEvent, Workspace, utcnow
from app.schemas import ApproveIn, PlanIn, ScoutIn
from app.security import Principal, current_principal
from app.usage import can_start_run, usage_summary

router = APIRouter(prefix="/api", tags=["research"])
SCOUT_TTL_DAYS = 14


def _workspace(session: Session, p: Principal) -> Workspace:
    return session.get(Workspace, p.workspace_id)


def _run(session: Session, p: Principal, run_id: str) -> Run:
    run = session.scalar(select(Run).where(Run.id == run_id, Run.workspace_id == p.workspace_id))
    if run is None:  # 404, not 403: never reveal that another workspace's run exists
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Run not found")
    return run


def _run_out(run: Run) -> dict:
    return {
        "id": run.id,
        "status": run.status,
        "stage": run.stage,
        "depth": run.depth,
        "brief": run.brief,
        "plan": run.plan,
        "progress": run.progress or {},
        "competitor_candidates": run.competitor_candidates,
        "approved_competitors": run.approved_competitors,
        "token_budget": run.token_budget,
        "tokens_used": run.tokens_used,
        "budget_stopped": run.budget_stopped,
        "error": run.error,
        "created_at": run.created_at.isoformat() if run.created_at else None,
        "finished_at": run.finished_at.isoformat() if run.finished_at else None,
    }


def _maybe_run_now(session: Session, run: Run) -> Run:
    if not settings.run_in_request:
        return run
    from app.worker import run_now

    run_now(run.id)
    session.refresh(run)
    return run


@router.post("/intake/scout")
async def intake_scout(body: ScoutIn, p: Principal = Depends(current_principal),
                       session: Session = Depends(get_session)) -> dict:
    industry = body.industry.strip()
    key = f"scout:{normalize(industry)}"
    cached = cache_get(key)
    if cached is not None:
        return {"options": to_options(cached), "from_cache": True}
    engine = make_engine(token_budget=10_000)
    try:
        scan = await engine.scout(industry)
    except (QuotaExhausted, BudgetExhausted):
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "The free models are busy right now, try again in a minute")
    except NoProviders as e:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(e))
    finally:
        await engine.aclose()
    cache_put(key, "scout", scan, SCOUT_TTL_DAYS)
    return {"options": to_options(scan), "from_cache": False}


@router.post("/plan")
def preview_plan(body: PlanIn, p: Principal = Depends(current_principal),
                 session: Session = Depends(get_session)) -> dict:
    plan = build_plan(body.brief, body.checkpoint)
    ok, usage = can_start_run(session, _workspace(session, p))
    return {"plan": plan.model_dump(), "usage": usage, "affordable": ok}


@router.post("/runs", status_code=201)
def create_run(body: PlanIn, p: Principal = Depends(current_principal),
               session: Session = Depends(get_session)) -> dict:
    if body.brief.document_ids:
        mine = set(session.scalars(select(Document.id).where(
            Document.workspace_id == p.workspace_id, Document.id.in_(body.brief.document_ids))).all())
        if mine != set(body.brief.document_ids):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found")
    plan = build_plan(body.brief, body.checkpoint)
    brief = body.brief.model_copy(update={"modules": plan.modules})  # with prerequisites the planner added
    workspace = _workspace(session, p)
    ok, usage = can_start_run(session, workspace)
    if not ok:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            {"message": f"You've used today's {usage['daily_run_limit']} free runs. More tomorrow.", "usage": usage},
        )
    run = Run(
        workspace_id=workspace.id,
        created_by=p.user.id,
        depth=brief.depth,
        brief=brief.model_dump(),
        plan=plan.model_dump(),
        checkpoint=plan.checkpoint,
        token_budget=plan.token_budget,
        progress={m: {"status": "queued", "findings": 0} for m in plan.modules} | {"summary": {"status": "queued", "findings": 0}},
    )
    session.add(run)
    session.flush()
    session.add(RunEvent(run_id=run.id, workspace_id=workspace.id, kind="stage", message="Run queued"))
    session.commit()
    return _run_out(_maybe_run_now(session, run))


@router.get("/runs")
def list_runs(p: Principal = Depends(current_principal), session: Session = Depends(get_session)) -> list[dict]:
    runs = session.scalars(
        select(Run).where(Run.workspace_id == p.workspace_id).order_by(Run.created_at.desc()).limit(50)
    ).all()
    return [_run_out(r) for r in runs]


@router.get("/runs/{run_id}")
def get_run(run_id: str, p: Principal = Depends(current_principal), session: Session = Depends(get_session)) -> dict:
    return _run_out(_run(session, p, run_id))


@router.get("/runs/{run_id}/events")
def run_events(run_id: str, after: int = 0, p: Principal = Depends(current_principal),
               session: Session = Depends(get_session)) -> list[dict]:
    _run(session, p, run_id)
    events = session.scalars(
        select(RunEvent).where(RunEvent.run_id == run_id, RunEvent.id > after).order_by(RunEvent.id).limit(200)
    ).all()
    return [{"id": e.id, "ts": e.ts.isoformat(), "kind": e.kind, "message": e.message, "data": e.data} for e in events]


@router.post("/runs/{run_id}/approve")
def approve_competitors(run_id: str, body: ApproveIn, p: Principal = Depends(current_principal),
                        session: Session = Depends(get_session)) -> dict:
    run = _run(session, p, run_id)
    if run.status != "awaiting_approval":
        raise HTTPException(status.HTTP_409_CONFLICT, "This run is not waiting for a competitor review")
    names = [n.strip() for n in body.competitors if n.strip()]
    run.approved_competitors = list(dict.fromkeys(names))
    run.stage = "profiling"
    run.status = "queued"
    run.locked_by = None
    session.add(RunEvent(run_id=run.id, workspace_id=run.workspace_id, kind="checkpoint",
                         message=f"Competitor list approved ({len(run.approved_competitors)})"))
    session.commit()
    return _run_out(_maybe_run_now(session, run))


@router.post("/runs/{run_id}/cancel")
def cancel_run(run_id: str, p: Principal = Depends(current_principal), session: Session = Depends(get_session)) -> dict:
    run = _run(session, p, run_id)
    if run.status in ("done", "failed", "cancelled"):
        raise HTTPException(status.HTTP_409_CONFLICT, "This run has already finished")
    run.status = "cancelled"
    run.finished_at = utcnow()
    session.commit()
    return _run_out(run)


def _report_data(session: Session, run: Run) -> dict:
    reports = session.scalars(select(Report).where(Report.run_id == run.id)).all()
    findings = session.scalars(select(Finding).where(Finding.run_id == run.id).order_by(Finding.created_at)).all()
    return {
        "run": _run_out(run),
        "reports": [{"module": r.module, "title": r.title, "markdown": r.markdown, "data": r.data} for r in reports],
        "findings": [
            {"id": f.id, "module": f.module, "claim": f.claim, "type": f.type, "entity": f.entity,
             "sources": f.sources, "date_of_fact": f.date_of_fact, "confidence": f.confidence,
             "fallback_model": any(src.get("fallback_model") for src in (f.sources or []))}
            for f in findings
        ],
    }


@router.get("/runs/{run_id}/report")
def run_report(run_id: str, p: Principal = Depends(current_principal), session: Session = Depends(get_session)) -> dict:
    return _report_data(session, _run(session, p, run_id))


@router.get("/runs/{run_id}/export.md", response_class=PlainTextResponse)
def export_markdown(run_id: str, p: Principal = Depends(current_principal), session: Session = Depends(get_session)):
    data = _report_data(session, _run(session, p, run_id))
    if not data["reports"]:
        raise HTTPException(status.HTTP_409_CONFLICT, "The report isn't ready yet")
    slug = "".join(c if c.isalnum() else "-" for c in (data["run"]["brief"] or {}).get("industry", "report").lower()).strip("-")
    return PlainTextResponse(run_markdown(data["run"], data["reports"], data["findings"]), media_type="text/markdown",
                             headers={"Content-Disposition": f'attachment; filename="{slug[:60] or "report"}.md"'})


@router.get("/usage")
def usage(p: Principal = Depends(current_principal), session: Session = Depends(get_session)) -> dict:
    return usage_summary(session, _workspace(session, p))
