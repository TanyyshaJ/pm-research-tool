# PM Research Tool

Type an industry, pick a focus from a few chips, and get an evidence-backed market and competitor report, with every claim linked to its source. Built as a multi-tenant web app for product managers.

Architecture and design decisions: [architecture doc](https://claude.ai/artifact/Dt9gKcG3Fut3pzVe7a38zS).

## What it does (free engine, phases 0-4)

Everything runs on free tiers. No run costs money.

- **Intake**: one search box, then option chips from a quick live scan of the industry (Industry Scout, cached across users for 14 days). Optional: your product's name, website and a one-line description, plus uploaded documents (PDF, Word, PowerPoint, Markdown).
- **Plan preview**: the agents picked, prerequisites the planner added, estimated tokens and a hard token budget, shown before the run starts.
- **Eight agents, one tab each**, plus a Summary and a Sources tab:

| Tab | Agent | What it answers |
|---|---|---|
| Summary | Synthesizer | Bottom line, key numbers, what matters, top opportunities, next questions |
| Market | Industry Research | Market size estimates with source and year, growth, drivers, segments, regulation |
| Competitors | Competitor Analysis | Direct, indirect and emerging players; star product, valuation or funding, HQ, pricing (sortable, CSV) |
| Features | Feature Landscape | Feature matrix across the top competitors, tagged table stakes / differentiator / emerging (CSV) |
| Customers | Voice of Customer | Pains, complaints, praise, wishes and reasons to switch, quoted from Hacker News, Reddit and reviews |
| Pricing | Pricing and Business Models | Pricing model, free tier, plans and prices per competitor (sortable, CSV) |
| News | Trends and Moves | Dated timeline of funding, acquisitions, launches and partnerships from the last 12 months |
| Opportunities | Gaps and Opportunities | 4-7 ideas, each citing at least two findings, scored strong / moderate / thin on its evidence |
| Your product | Fit Check | Where your product sits, strengths, gaps against the field, a positioning angle (needs a product or docs) |
| Sources | Source Librarian | Every page used and the claims it supports |

- **Evidence rule**: every claim is a finding with a source URL and a quote that must appear on the page; findings whose quote isn't there are dropped. Tables (competitors, features, pricing, timeline) are built in code from cited findings, never written by a model.
- **Uploads stay private**: parsed locally (pypdf, python-docx, python-pptx), kept in your workspace, never cached, and only the few passages an agent needs are sent, and only to open-weight providers, never the Gemini fallback.
- **Exports**: Markdown (every tab, tables and a numbered source list) and PDF (the browser's print dialog with every tab laid out for paper), plus CSV per table.
- **Caution labels**: open-weight models (gpt-oss, Qwen on Groq; OpenRouter free models) come first. Gemini Flash is only a fallback, and every finding or section it wrote is marked.
- **Multi-tenant**: sign-up, one workspace per account, workspace isolation on every query (plus Postgres RLS policies), a daily run limit per workspace (`DAILY_RUN_LIMIT`, default 5), per-call token metering.

## How a run works

```
brief ──► planner (agents, token budget)
  stage 1 (parallel): Market · Competitor discovery · Customers · News
            ── your review of the competitor list ──
  stage 2 (parallel): Competitor profiles · Features + Pricing deep dives (one read of each competitor's pages)
  stage 3: feature matrix, pricing table, timeline (code) · tab write-ups · Opportunities · Fit Check · Summary
   every finding = claim + source URL + quote that must appear on the page
```

`app/engine/`: `providers.py` (free tiers and limits per model), `limiter.py` + `router.py` (keeps every call inside free limits, falls back on 429, enforces the token budget, keeps private calls off the fallback), `search.py` (DuckDuckGo, Tavily free key as fallback and for news), `reader.py`, `ranker.py`, `evidence.py` (findings whose quote isn't on the page are dropped), `modules.py` (scout, market, discovery, profiles, competitor matrix, report writer), `agents.py` (features, pricing, customers, news, opportunities, fit check, and the tables), `demo.py` (offline demo engine), `planner.py`. `app/documents.py` parses uploads; `app/export.py` builds the Markdown export.

Token budgets grow with the agents picked (`app/tiers.py`). With every agent except Fit Check:

| Depth | Scope | Estimate | Hard budget |
|---|---|---|---|
| Quick | 6 market searches, up to 15 competitors, 6 deep dives | ~90K tokens | ~180K |
| Standard | 8 searches, up to 30 competitors, 10 deep dives | ~150K tokens | ~300K |
| Deep | 10 searches, up to 50 competitors, 15 deep dives | ~270K tokens | ~540K |

Research stops at 85% of the budget; the report writer uses the rest. Shared caches (industry scan, competitor profiles, features and pricing per competitor, 14 days) make repeat industries much cheaper.

Keys (all free, set as environment variables, never commit them): `GROQ_API_KEY` (console.groq.com), optional `GEMINI_API_KEY` (aistudio.google.com), `OPENROUTER_API_KEY` (openrouter.ai), `TAVILY_API_KEY` (tavily.com, 1,000 searches a month). Then set `LLM_BACKEND=free`. `python -m scripts.run_free` runs the whole pipeline on both test industries without the web app and saves the Markdown report (`--product "Acme" --doc prd.pdf` adds Fit Check).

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
  engine/        free model router, search, reader, ranker, evidence checks, agents, planner, demo engine
  api/           auth, research and document endpoints
  documents.py   upload parsing and passage search (local, no API calls)
  export.py      Markdown export
  pipeline.py    run lifecycle (research -> checkpoint -> profiles -> synthesis)
  worker.py      database-backed job queue
  usage.py       daily run limit and token metering
  cache.py       shared industry cache (public data only)
  tiers.py       depth tiers and token budgets
backend/db/rls.sql   row-level security policies
backend/scripts/run_free.py   whole pipeline on the free engine, no web app
web/             Next.js app: home, intake, live run, report
```

## Differences from the architecture doc, on purpose

- **Job queue in Postgres instead of Temporal/Redis** for the MVP: one moving part, durable by stage, resumes after a worker restart. Temporal can replace `worker.py` when runs get longer.
- **Built-in email/password auth** instead of Clerk/Supabase so it runs with no third-party account; `security.current_principal` is the one seam to swap.
- **Planner is code, not an Opus call**: two fixed module recipes don't need model judgement yet.
- **BM25 instead of a local embedding model** for document passages: no model download, fits the free host's 512 MB.
- **PDF export through the browser's print dialog** instead of a server-side renderer: no extra dependencies on the free host.
- **Not built yet**: critic pass, follow-up chat, Word export, team invites, self-hosted SearXNG (search engines block cloud IPs, so Tavily's free tier carries search).
- **Plain CSS instead of Tailwind/shadcn** to keep the web app dependency-light.
