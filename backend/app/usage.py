"""Usage and limits for the free engine. Runs cost nothing, so the limits protect the shared
free-tier quotas: a number of runs per workspace per day, plus token totals for visibility."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import Run, UsageEntry, Workspace


def day_start(now: datetime | None = None) -> datetime:
    now = now or datetime.now(timezone.utc)
    return now.replace(hour=0, minute=0, second=0, microsecond=0)


def month_start(now: datetime | None = None) -> datetime:
    return day_start(now).replace(day=1)


def runs_today(session: Session, workspace_id: str) -> int:
    return int(session.scalar(
        select(func.count(Run.id)).where(Run.workspace_id == workspace_id, Run.created_at >= day_start())
    ) or 0)


def tokens_this_month(session: Session, workspace_id: str) -> int:
    total = session.scalar(
        select(func.coalesce(func.sum(UsageEntry.input_tokens + UsageEntry.output_tokens), 0)).where(
            UsageEntry.workspace_id == workspace_id, UsageEntry.created_at >= month_start()
        )
    )
    return int(total or 0)


def usage_summary(session: Session, workspace: Workspace) -> dict:
    used = runs_today(session, workspace.id)
    limit = settings.daily_run_limit
    return {
        "plan": workspace.plan,
        "runs_today": used,
        "daily_run_limit": limit,
        "runs_left_today": max(limit - used, 0),
        "tokens_this_month": tokens_this_month(session, workspace.id),
        "period_start": day_start().isoformat(),
    }


def can_start_run(session: Session, workspace: Workspace) -> tuple[bool, dict]:
    summary = usage_summary(session, workspace)
    return summary["runs_left_today"] > 0, summary
