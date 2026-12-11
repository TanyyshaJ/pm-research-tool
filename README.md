# PM Research Tool

Type an industry, pick a focus from a few chips, and get an evidence-backed market and competitor report, with every claim linked to its source. Built as a multi-tenant web app for product managers.

Architecture and design decisions: [architecture doc](https://claude.ai/artifact/Dt9gKcG3Fut3pzVe7a38zS).

## What's in phase 1 (free engine)

Everything runs on free tiers. No run costs money.

- **Intake**: one search box, then option chips from a quick live scan of the industry (Industry Scout, cached across users for 14 days).
- **Plan preview**: modules, depth, estimated tokens and a hard token budget, shown before the run starts.
- **Modules**: Market Research (parallel searches, passages picked by BM25, quotes checked against the page) and Competitor Analysis (discovery, your review of the list, then one profile per competitor, run in parallel).
- **Report**: executive summary, module reports with hoverable citations and confidence labels, competitor matrix built in code from cited findings (CSV export), full evidence table.
- **Caution labels**: open-weight models (gpt-oss, Qwen on Groq; OpenRouter free models) come first. Gemini Flash is only a fallback, and every finding or section it wrote is marked with a caution label.
- **Multi-tenant**: sign-up, one workspace per account, workspace isolation on every query (plus Postgres RLS policies), a daily run limit per workspace (`DAILY_RUN_LIMIT`, default 5), per-call token metering.

## How a run works

```
brief ──► planner (tasks, token budget)
            ├─ Market Research: search ─► read ─► BM25 passages ─► extract findings ─┐
            └─ Competitor discovery ── your review ──► profile per competitor ───────┴─► matrix + report writer
   every finding = claim + source URL + quote that must appear on the page
```

`app/engine/`: `providers.py` (free tiers and limits per model), `limiter.py` + `router.py` (keeps every call inside free limits, falls back on 429, enforces the token budget), `search.py` (DuckDuckGo, Tavily free key as fallback), `reader.py`, `ranker.py`, `evidence.py` (findings whose quote isn't on the page are dropped), `modules.py` (scout, market, discovery, profiles, matrix, report), `demo.py` (offline demo engine), `planner.py`.

| Depth | Scope | Estimate | Hard budget |
|---|---|---|---|
| Quick | 6 searches, up to 15 competitors | ~40K tokens | 80K |
| Standard | 8 searches, up to 30 competitors | ~80K tokens | 160K |
| Deep | 10 searches, up to 50 competitors | ~150K tokens | 300K |

Research stops at 90% of the budget; the report writer uses the rest.

Keys (all free, set as environment variables, never commit them): `GROQ_API_KEY` (console.groq.com), optional `GEMINI_API_KEY` (aistudio.google.com), `OPENROUTER_API_KEY` (openrouter.ai), `TAVILY_API_KEY` (tavily.com, 1,000 searches a month). Then set `LLM_BACKEND=free`. `python -m scripts.phase0_free` runs both test industries directly and prints tokens, time and 429s.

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

With `LLM_BACKEND=fake` (the default) the whole product works end to end with clearly labelled demo data and needs no keys. For live research set `LLM_BACKEND=free` and the free keys above.

Postgres: `docker compose up -d db`, set `DATABASE_URL=postgresql+psycopg://pmr:pmr@localhost:5432/pmr`, start the API once to create tables, then `psql "$DATABASE_URL" -f backend/db/rls.sql`. In production run the worker separately with `INLINE_WORKER=0` on the API and `python -m app.worker` as its own process.

Tests: `cd backend && pytest`.

### Real reports with no API cost

Two real Quick-depth reports, researched by hand on 2026-11-30 (Voice AI for customer service, and test management platforms), ship with the app in `backend/app/sample_reports/`. Every claim links to its source. With the demo model, each new workspace gets both reports on sign-up (`SAMPLE_REPORTS=0` turns this off). To load them into an existing account: `cd backend && python -m scripts.import_report app/sample_reports/voice-ai.json --email you@example.com`.

The findings and report text live in `docs/reports/src/`; run `python docs/reports/src/build.py` after editing them.

## Host it for free (Vercel web + Render API + Neon database)

A live run takes 2-3 minutes. That is too long for a Vercel function on the free Hobby plan (5-minute cap, and Vercel's proxy gives up if the backend sends nothing for 2 minutes). So the API runs on Render's free plan, where runs execute in the background inside the API process. The web app stays on Vercel.

1. **Database.** Create a free Postgres project at https://neon.tech and copy its connection string.
2. **API on Render.** At https://dashboard.render.com choose **New > Blueprint**, pick this repo (it reads `render.yaml`), and fill in the secret values when asked: `DATABASE_URL` (from Neon), `GROQ_API_KEY`, `TAVILY_API_KEY`, and optionally `GEMINI_API_KEY` and `OPENROUTER_API_KEY`. Open `https://<service>.onrender.com/api/health` and check it answers `{"ok": true, ...}`.
3. **Web on Vercel.** At https://vercel.com/new import this repo, set **Root Directory** to `web`, add `API_URL` = the Render URL, and deploy.
4. Open the Vercel URL and sign up.

The free Render service sleeps after 15 minutes with no traffic, so the first visit after a break takes about a minute to wake up. It stays awake while a run is going, because the run page checks progress every few seconds.

Keys go only in the Render dashboard, never in the repo or in chat.

The API can still be hosted on Vercel with the demo model (`backend/vercel.json`, `RUN_IN_REQUEST` on by default there), but live runs need Render or another always-on host.

## Layout

```
backend/app/
  engine/        free model router, search, reader, ranker, evidence checks, modules, planner, demo engine
  api/           auth and research endpoints
  pipeline.py    run lifecycle (research -> checkpoint -> profiles -> synthesis)
  worker.py      database-backed job queue
  usage.py       daily run limit and token metering
  cache.py       shared industry cache (public data only)
  tiers.py       depth tiers and token budgets
backend/db/rls.sql   row-level security policies
backend/scripts/phase0_free.py   live run of the two test industries on the free engine
web/             Next.js app: home, intake, live run, report
```

## Differences from the architecture doc, on purpose

- **Job queue in Postgres instead of Temporal/Redis** for the MVP: one moving part, durable by stage, resumes after a worker restart. Temporal can replace `worker.py` when runs get longer.
- **Built-in email/password auth** instead of Clerk/Supabase so it runs with no third-party account; `security.current_principal` is the one seam to swap.
- **Planner is code, not an Opus call**: two fixed module recipes don't need model judgement yet.
- **Critic pass, other three modules, follow-up chat, PDF/Word export, invites**: phase 2.
- **Plain CSS instead of Tailwind/shadcn** to keep the web app dependency-light.
