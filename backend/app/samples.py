"""Hand-run sample reports that can be loaded into a workspace as finished runs.

The JSON files in ``sample_reports/`` are built by ``docs/reports/src/build.py``. Each holds
``brief``, ``findings`` (each with a ``ref`` like F1) and ``reports`` (module, title, markdown,
data). Citations in the Markdown use the same refs.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from app.agents.planner import build_plan
from app.models import Finding, Report, Run, RunEvent, utcnow
from app.schemas import Brief

SAMPLE_DIR = Path(__file__).parent / "sample_reports"


def sample_files() -> list[Path]:
    return sorted(SAMPLE_DIR.glob("*.json"))


def import_report_data(s: Session, data: dict[str, Any], workspace_id: str, user_id: str) -> str:
    brief = Brief.model_validate(data["brief"])
    plan = build_plan(brief, checkpoint=False)
    run = Run(
        workspace_id=workspace_id,
        created_by=user_id,
        status="done",
        stage="done",
        depth=brief.depth,
        brief=brief.model_dump(),
        plan=plan.model_dump(),
        checkpoint=False,
        estimate_usd=plan.estimate_usd,
        budget_usd=plan.budget_usd,
        spent_usd=0.0,
        competitor_candidates=data.get("competitor_candidates"),
        approved_competitors=data.get("approved_competitors"),
        progress={
            m: {"status": "done", "findings": sum(1 for f in data["findings"] if f["module"] == m)}
            for m in brief.modules
        } | {"summary": {"status": "done", "findings": len(data["findings"]), "last": "Imported"}},
        started_at=utcnow(),
        finished_at=utcnow(),
    )
    s.add(run)
    s.flush()
    refs: dict[str, str] = {}
    for f in data["findings"]:
        row = Finding(
            workspace_id=workspace_id,
            run_id=run.id,
            module=f["module"],
            claim=f["claim"],
            type=f["type"],
            entity=f.get("entity", ""),
            sources=f["sources"],
            date_of_fact=f.get("date_of_fact", ""),
            confidence=f.get("confidence", "medium"),
            agent=f.get("agent", "hand-run"),
        )
        s.add(row)
        s.flush()
        refs[f["ref"]] = row.id
    for r in data["reports"]:
        s.add(Report(workspace_id=workspace_id, run_id=run.id, module=r["module"], title=r["title"],
                     markdown=r["markdown"], data={**r.get("data", {}), "refs": refs}))
    s.add(RunEvent(run_id=run.id, workspace_id=workspace_id, kind="done",
                   message=f"Sample report, researched by hand: {len(refs)} findings"))
    return run.id


def add_sample_reports(s: Session, workspace_id: str, user_id: str) -> list[str]:
    return [import_report_data(s, json.loads(p.read_text()), workspace_id, user_id) for p in sample_files()]
