"""Run the whole app pipeline on the free engine, without the web app, and save the report.

Costs nothing. Needs GROQ_API_KEY (and TAVILY_API_KEY on cloud servers, where DuckDuckGo shows
a captcha); GEMINI_API_KEY and OPENROUTER_API_KEY are optional fallbacks.

    cd backend
    pip install -e .
    python -m scripts.run_free                                   # both test industries, quick, all agents
    python -m scripts.run_free --industry "Voice AI" --depth standard --doc ../my-prd.pdf --product "Acme"

Uses a throwaway SQLite database. Writes <industry>.md (the Markdown export) and <industry>.json
(reports, findings, usage) to ./free-runs-out/ and prints tokens per agent and provider.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import tempfile
import time
from collections import defaultdict
from pathlib import Path

os.environ["LLM_BACKEND"] = "free"
os.environ.setdefault("DATABASE_URL", f"sqlite:///{tempfile.mkdtemp()}/free-run.db")
os.environ["INLINE_WORKER"] = "0"

from sqlalchemy import select  # noqa: E402

from app.db import init_db, session_scope  # noqa: E402
from app.documents import to_text  # noqa: E402
from app.engine.planner import build_plan  # noqa: E402
from app.export import run_markdown  # noqa: E402
from app.models import Document, Finding, Membership, Report, Run, UsageEntry, User, Workspace  # noqa: E402
from app.pipeline import execute_run  # noqa: E402
from app.schemas import ALL_MODULES, Brief  # noqa: E402

INDUSTRIES = ["Voice AI agents for customer service", "Test management platforms"]


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def setup(docs: list[str]) -> tuple[str, str, list[str]]:
    init_db()
    with session_scope() as s:
        user = User(email=f"cli-{time.time_ns()}@local", password_hash="-")
        ws = Workspace(name="CLI")
        s.add_all([user, ws])
        s.flush()
        s.add(Membership(user_id=user.id, workspace_id=ws.id))
        ids = []
        for path in docs:
            kind, text = to_text(Path(path).name, Path(path).read_bytes())
            d = Document(workspace_id=ws.id, uploaded_by=user.id, filename=Path(path).name, kind=kind,
                         chars=len(text), text=text)
            s.add(d)
            s.flush()
            ids.append(d.id)
        return user.id, ws.id, ids


async def one(industry: str, depth: str, modules: list[str], product: str, docs: list[str], out: Path) -> None:
    user_id, ws_id, doc_ids = setup(docs)
    brief = Brief(industry=industry, depth=depth, modules=modules, product_name=product, document_ids=doc_ids)
    plan = build_plan(brief, checkpoint=False)
    brief = brief.model_copy(update={"modules": plan.modules})
    with session_scope() as s:
        run = Run(workspace_id=ws_id, created_by=user_id, depth=depth, brief=brief.model_dump(), plan=plan.model_dump(),
                  checkpoint=False, token_budget=plan.token_budget, progress={})
        s.add(run)
        s.flush()
        run_id = run.id
    started = time.monotonic()
    await execute_run(run_id)
    secs = time.monotonic() - started
    with session_scope() as s:
        run = s.get(Run, run_id)
        run_d = {"brief": run.brief, "depth": run.depth, "status": run.status, "error": run.error,
                 "tokens_used": run.tokens_used, "token_budget": run.token_budget}
        reports = [{"module": r.module, "title": r.title, "markdown": r.markdown, "data": r.data}
                   for r in s.scalars(select(Report).where(Report.run_id == run_id)).all()]
        findings = [{"id": f.id, "module": f.module, "claim": f.claim, "type": f.type, "entity": f.entity,
                     "sources": f.sources, "date_of_fact": f.date_of_fact, "confidence": f.confidence,
                     "fallback_model": any(x.get("fallback_model") for x in f.sources or [])}
                    for f in s.scalars(select(Finding).where(Finding.run_id == run_id).order_by(Finding.created_at)).all()]
        usage: dict[tuple[str, str], list[int]] = defaultdict(lambda: [0, 0, 0])
        for u in s.scalars(select(UsageEntry).where(UsageEntry.run_id == run_id)).all():
            key = (u.agent.split("/")[0], u.model)
            usage[key][0] += 1
            usage[key][1] += u.input_tokens
            usage[key][2] += u.output_tokens
    name = slug(industry)
    if reports:
        (out / f"{name}.md").write_text(run_markdown(run_d, reports, findings))
    (out / f"{name}.json").write_text(json.dumps(
        {"run": run_d, "seconds": round(secs), "reports": reports, "findings": findings,
         "usage": [{"agent": a, "lane": lane, "calls": v[0], "in": v[1], "out": v[2]} for (a, lane), v in sorted(usage.items())]},
        indent=2, default=str))
    per_mod: dict[str, int] = defaultdict(int)
    for f in findings:
        per_mod[f["module"]] += 1
    print(f"\n== {industry} ({depth}): {run_d['status']} in {secs:.0f}s, {run_d['tokens_used']:,} of "
          f"{run_d['token_budget']:,} tokens, {len(findings)} findings {dict(per_mod)}")
    if run_d["error"]:
        print("error:", run_d["error"])
    print(f"{'agent':<16} {'provider:model':<44} {'calls':>5} {'in':>8} {'out':>7}")
    for (a, lane), v in sorted(usage.items()):
        print(f"{a:<16} {lane:<44} {v[0]:>5} {v[1]:>8,} {v[2]:>7,}")


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--industry", action="append")
    ap.add_argument("--depth", default="quick", choices=["quick", "standard", "deep"])
    ap.add_argument("--modules", default=",".join(m for m in ALL_MODULES if m != "fit_check"))
    ap.add_argument("--product", default="")
    ap.add_argument("--doc", action="append", default=[])
    args = ap.parse_args()
    out = Path("free-runs-out")
    out.mkdir(exist_ok=True)
    mods = args.modules.split(",")
    if (args.product or args.doc) and "fit_check" not in mods:
        mods.append("fit_check")
    for industry in args.industry or INDUSTRIES:
        await one(industry, args.depth, mods, args.product, args.doc, out)


if __name__ == "__main__":
    asyncio.run(main())
