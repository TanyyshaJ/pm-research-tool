"""Background worker: claims queued runs from Postgres and executes them.

A database-backed queue keeps the MVP to one moving part (no Temporal or Redis yet). Claims
are atomic (UPDATE ... WHERE locked_by IS NULL) and a run whose worker stops sending
heartbeats for 10 minutes is picked up again from its last saved stage.

Run it with ``python -m app.worker``, or set INLINE_WORKER=1 to run it inside the API.
"""

from __future__ import annotations

import asyncio
import logging
import os
import socket
from datetime import timedelta

from sqlalchemy import or_, select, update

from app.db import init_db, session_scope
from app.models import Run, utcnow
from app.pipeline import execute_run

log = logging.getLogger(__name__)
WORKER_ID = f"{socket.gethostname()}:{os.getpid()}"
STALE_AFTER = timedelta(minutes=10)
MAX_CONCURRENT_RUNS = int(os.environ.get("MAX_CONCURRENT_RUNS", "3"))


def claim_next() -> str | None:
    with session_scope() as s:
        stale = utcnow() - STALE_AFTER
        candidate = s.scalar(
            select(Run.id)
            .where(
                or_(
                    (Run.status == "queued") & Run.locked_by.is_(None),
                    Run.status.in_(("running", "synthesizing")) & (Run.heartbeat_at < stale),
                )
            )
            .order_by(Run.created_at)
            .limit(1)
        )
        if candidate is None:
            return None
        claimed = s.execute(
            update(Run)
            .where(Run.id == candidate)
            .where(or_(Run.locked_by.is_(None), Run.heartbeat_at < stale))
            .values(locked_by=WORKER_ID, heartbeat_at=utcnow(), status="running")
        ).rowcount
        return candidate if claimed else None


def run_now(run_id: str) -> None:
    """Claim one queued run and execute it to its next stop (done, failed or a checkpoint).

    Used when RUN_IN_REQUEST is on: serverless functions freeze after the response, so the
    request that queues a run also executes it. Call from a sync endpoint (no running loop).
    """
    with session_scope() as s:
        claimed = s.execute(
            update(Run)
            .where(Run.id == run_id, Run.status == "queued", Run.locked_by.is_(None))
            .values(locked_by=WORKER_ID, heartbeat_at=utcnow(), status="running")
        ).rowcount
    if claimed:
        asyncio.run(execute_run(run_id))


async def worker_loop(poll_seconds: float = 2.0) -> None:
    active: set[asyncio.Task] = set()
    while True:
        try:
            while len(active) < MAX_CONCURRENT_RUNS and (run_id := claim_next()):
                log.info("claimed run %s", run_id)
                task = asyncio.create_task(execute_run(run_id))
                active.add(task)
                task.add_done_callback(active.discard)
        except Exception:
            log.exception("worker poll failed")
        await asyncio.sleep(poll_seconds)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    init_db()
    asyncio.run(worker_loop())
