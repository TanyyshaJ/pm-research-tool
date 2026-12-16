from __future__ import annotations

import asyncio
import contextlib
import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import auth, documents, runs
from app.config import ON_VERCEL, settings
from app.db import init_db

logging.basicConfig(level=logging.INFO)

if ON_VERCEL:
    # Serverless platforms may skip ASGI lifespan events, so create tables on import.
    init_db()


@contextlib.asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    task = None
    if settings.inline_worker:
        from app.worker import worker_loop

        task = asyncio.create_task(worker_loop())
    yield
    if task:
        task.cancel()


app = FastAPI(title="PM Research Tool", version="0.3.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(auth.router)
app.include_router(runs.router)
app.include_router(documents.router)


@app.get("/api/health")
def health() -> dict:
    return {"ok": True, "llm_backend": settings.llm_backend}
