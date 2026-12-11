"""Load a hand-made research report (JSON) into a workspace as a finished run.

Used to review real reports in the app without API credits (the research is done by hand
or elsewhere). Usage:

    cd backend
    python -m scripts.import_report ../docs/reports/voice-ai.json --email you@example.com

The JSON holds ``brief``, ``findings`` (each with a ``ref`` like F1) and ``reports``
(module, title, markdown, data). Citations in the Markdown use the same refs.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from sqlalchemy import select

from app.agents.planner import build_plan
from app.db import init_db, session_scope
from app.models import Finding, Membership, Report, Run, RunEvent, User, utcnow
from app.schemas import Brief


def import_report(path: Path, email: str) -> str:
    data = json.loads(path.read_text())
    brief = Brief.model_validate(data["brief"])
    with session_scope() as s:
        user = s.scalar(select(User).where(User.email == email.strip().lower()))
        if user is None:
            raise SystemExit(f"No account for {email}. Sign up in the app first.")
        ws_id = s.scalar(select(Membership.workspace_id).where(Membership.user_id == user.id))
        plan = build_plan(brief, checkpoint=False)
        run = Run(
            workspace_id=ws_id,
            created_by=user.id,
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
                workspace_id=ws_id,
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
            s.add(Report(workspace_id=ws_id, run_id=run.id, module=r["module"], title=r["title"],
                         markdown=r["markdown"], data={**r.get("data", {}), "refs": refs}))
        s.add(RunEvent(run_id=run.id, workspace_id=ws_id, kind="done",
                       message=f"Imported hand-run report: {len(refs)} findings"))
        return run.id


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("path", type=Path)
    parser.add_argument("--email", required=True)
    args = parser.parse_args()
    init_db()
    print("run id:", import_report(args.path, args.email))
