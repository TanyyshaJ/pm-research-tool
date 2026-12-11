# PM Research Tool

Type an industry, pick a focus from a few chips, and get an evidence-backed market and competitor report, with every claim linked to its source. Built as a multi-tenant web app for product managers.

Architecture and design decisions: [architecture doc](https://claude.ai/artifact/Dt9gKcG3Fut3pzVe7a38zS).

## What's in the MVP (phase 1)

- **Intake**: one search box, then option chips from a quick live scan of the industry (Industry Scout, cached across users for 14 days).
- **Plan preview**: modules, depth, estimated cost and a hard cost ceiling, shown before anything is spent.
- **Modules**: Market Research (parallel research angles) and Competitor Analysis (discovery, your review of the list, then one profile sub-agent per competitor).
- **Report**: executive summary, module reports with hoverable citations and confidence labels, competitor matrix (CSV export), full evidence table.
- **Multi-tenant**: sign-up, one workspace per account, workspace isolation on every query (plus Postgres RLS policies), monthly allowance per workspace, per-call usage metering, runs refused before they start if they could overspend.

## How a run works

```
brief ──► Research Lead (plan, budget)
            ├─ Market Research: N angle sub-agents (Sonnet 5.5) ─┐
            └─ Competitor discovery (Sonnet 5.5) ── your review ─┴─► profile sub-agents (Sonnet 5.5)
                                                                         │
   every page read goes through the Source Librarian (Haiku 5.5)         ▼
   findings (claim, source, quote, date, confidence) ──────────► Synthesizer (Opus 5.5) ──► report
```

Cost control: cheapest model per job, research models never read raw pages, the shared brief is prompt-cached, each tier has a hard ceiling (research stops at 90%, synthesis uses the rest), and public competitor profiles are reused from the shared cache.

| Depth | Scope | Estimate | Hard ceiling |
|---|---|---|---|
| Quick | 2 angles, 5 competitors | ~$1.10 | $2.00 |
| Standard | 4 angles, 12 competitors | ~$2.75 | $4.50 |
| Deep | 6 angles, 25 competitors | ~$7.50 | $12.00 |

## Free engine (v2, in progress)

v2 runs on free tiers only: open-weight models (gpt-oss, Qwen) on Groq, OpenRouter and Cloudflare, Gemini Flash as a closed-weight fallback whose findings carry a caution label, DuckDuckGo or self-hosted SearXNG for search, and our own page reader. Plan: [v2 plan](https://claude.ai/artifact/5yZQYRQhYAAsK4qbqi2qHM).

```bash
cd backend && pip install -e ".[free]"
export GROQ_API_KEY=...        # free at console.groq.com (any one key is enough)
export GEMINI_API_KEY=...      # optional fallback, free at aistudio.google.com
export OPENROUTER_API_KEY=...  # optional overflow, free at openrouter.ai
python -m scripts.phase0_free  # Voice AI + test management, prints tokens, time and 429s
```

`app/engine/`: `providers.py` (free tiers and limits), `limiter.py` + `router.py` (keeps every call inside free limits, falls back on 429), `search.py`, `reader.py`, `ranker.py` (passage picking so models never read whole pages), `evidence.py` (findings whose quote isn't on the page are dropped), `agents.py` (Market and Competitors, run in parallel).

## Run it locally

Requirements: Python 3.11+, Node 20+. Postgres is optional for local dev (SQLite is the default).

```bash
# Backend (free demo model, no API key needed)
python -m venv .venv && . .venv/bin/activate
pip install -e "backend[dev]"
cd backend && uvicorn app.main:app --reload --port 8000

# Web app, in a second terminal
cd web && npm install && npm run dev
# open http://localhost:3000
```

With `LLM_BACKEND=fake` (the default) the whole product works end to end with clearly labelled demo data and costs nothing. For live research set `LLM_BACKEND=anthropic` and `ANTHROPIC_API_KEY` (each run then costs real money within its ceiling).

Postgres: `docker compose up -d db`, set `DATABASE_URL=postgresql+psycopg://pmr:pmr@localhost:5432/pmr`, start the API once to create tables, then `psql "$DATABASE_URL" -f backend/db/rls.sql`. In production run the worker separately with `INLINE_WORKER=0` on the API and `python -m app.worker` as its own process.

Tests: `cd backend && pytest`.

### Real reports with no API cost

Two real Quick-depth reports, researched by hand on 2026-11-30 (Voice AI for customer service, and test management platforms), ship with the app in `backend/app/sample_reports/`. Every claim links to its source. With the demo model, each new workspace gets both reports on sign-up (`SAMPLE_REPORTS=0` turns this off). To load them into an existing account: `cd backend && python -m scripts.import_report app/sample_reports/voice-ai.json --email you@example.com`.

The findings and report text live in `docs/reports/src/`; run `python docs/reports/src/build.py` after editing them.

## Host it on Vercel (free)

The app runs as two Vercel projects from this repo plus a free Neon Postgres database. With the default demo model nothing calls the Anthropic API, so hosting costs nothing on Vercel's Hobby plan (meant for personal, non-commercial use) and Neon's free plan.

1. **API.** At https://vercel.com/new, import this repo. Set **Root Directory** to `backend` and deploy.
2. **Database.** In that project, open **Storage**, create a **Neon** Postgres database (free plan), and connect it to the project. This sets `DATABASE_URL`. Then **Redeploy** from the Deployments tab. Open `https://<api-project>.vercel.app/api/health` to check it answers `{"ok": true, ...}`.
3. **Web app.** Import the same repo again as a second project. Set **Root Directory** to `web`, add the environment variable `API_URL` = the API project's URL (for example `https://pm-research-api.vercel.app`), and deploy.
4. Open the web project's URL and sign up. Both sample reports are in your workspace, and new runs use the demo model.

Optional settings on the API project: `JWT_SECRET` (a long random string; without it one is derived from the database URL), and, for live research later, `LLM_BACKEND=anthropic` with `ANTHROPIC_API_KEY`. On Vercel a run executes inside the request that starts it (`RUN_IN_REQUEST`, on by default there), which suits the demo model; live runs need a longer-running worker (see Postgres notes above).

## Layout

```
backend/app/
  agents/        scout, planner, sub-agent loop, librarian, modules, synthesizer, prompts, metering
  api/           auth and research endpoints
  pipeline.py    run lifecycle (research -> checkpoint -> profiles -> synthesis)
  worker.py      database-backed job queue
  usage.py       allowance and metering
  cache.py       shared industry cache (public data only)
  tiers.py       models by role, prices, depth budgets
backend/db/rls.sql   row-level security policies
backend/scripts/phase0_measure.py   live cost measurement on the two test industries
web/             Next.js app: home, intake, live run, report
```

## Differences from the architecture doc, on purpose

- **Job queue in Postgres instead of Temporal/Redis** for the MVP: one moving part, durable by stage, resumes after a worker restart. Temporal can replace `worker.py` when runs get longer.
- **Built-in email/password auth** instead of Clerk/Supabase so it runs with no third-party account; `security.current_principal` is the one seam to swap.
- **Planner is code, not an Opus call**: two fixed module recipes don't need model judgement yet.
- **Critic pass, other three modules, follow-up chat, PDF/Word export, invites**: phase 2.
- **Plain CSS instead of Tailwind/shadcn** to keep the web app dependency-light.
