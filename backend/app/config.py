"""Settings read from the environment. Nothing secret has a default."""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass, field


def _env(name: str, default: str | None = None) -> str | None:
    value = os.environ.get(name)
    return value if value not in (None, "") else default


# Vercel sets VERCEL=1 at build and run time. Serverless functions can't keep a worker loop
# alive between requests, so there a run executes inside the request that queued it.
ON_VERCEL = _env("VERCEL") == "1"


def _database_url() -> str:
    # Hosted Postgres (Neon via the Vercel Marketplace, Supabase, ...) hands out postgres:// URLs;
    # SQLAlchemy needs the driver named.
    url = _env("DATABASE_URL") or _env("POSTGRES_URL") or "sqlite:///./pmresearch.db"
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


def _jwt_secret() -> str:
    explicit = _env("JWT_SECRET")
    if explicit:
        return explicit
    url = _database_url()
    if url.startswith("sqlite"):
        return "dev-only-change-me"
    # No secret set on a hosted database: derive one from the database URL, which already holds
    # the database password and is never sent to the browser. Setting JWT_SECRET is still better.
    return hashlib.sha256(b"pmr-jwt:" + url.encode()).hexdigest()


@dataclass(frozen=True)
class Settings:
    database_url: str = field(default_factory=_database_url)
    # Used to sign session tokens. Set JWT_SECRET in any shared environment.
    jwt_secret: str = field(default_factory=_jwt_secret)
    jwt_ttl_hours: int = field(default_factory=lambda: int(_env("JWT_TTL_HOURS", "168")))
    cors_origins: list[str] = field(
        default_factory=lambda: (_env("CORS_ORIGINS", "http://localhost:3000") or "").split(",")
    )
    # "anthropic" calls the real API (needs ANTHROPIC_API_KEY or an `ant auth login` profile).
    # "fake" returns canned agent output so the whole app can be exercised for free.
    llm_backend: str = field(default_factory=lambda: _env("LLM_BACKEND", "fake"))
    # Run the worker loop inside the API process (handy for local dev).
    inline_worker: bool = field(
        default_factory=lambda: _env("INLINE_WORKER", "0" if ON_VERCEL else "1") == "1"
    )
    # Execute a run inside the request that queues it (serverless hosting, demo model).
    run_in_request: bool = field(
        default_factory=lambda: _env("RUN_IN_REQUEST", "1" if ON_VERCEL else "0") == "1"
    )
    # Give every new workspace the two hand-run sample reports. On by default with the demo model.
    sample_reports: bool = field(
        default_factory=lambda: _env("SAMPLE_REPORTS", "1" if _env("LLM_BACKEND", "fake") == "fake" else "0") == "1"
    )
    # Default monthly allowance for a new workspace, in US dollars of model + search spend.
    default_monthly_budget_usd: float = field(
        default_factory=lambda: float(_env("DEFAULT_MONTHLY_BUDGET_USD", "25"))
    )
    max_parallel_subagents: int = field(
        default_factory=lambda: int(_env("MAX_PARALLEL_SUBAGENTS", "8"))
    )


settings = Settings()
