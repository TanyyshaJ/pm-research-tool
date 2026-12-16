"""Phase 2 and 3 agents on the free engine: Features, Pricing, Customers, News, Opportunities
and Fit Check, plus the code that turns their findings into tables (no model calls there).

Same rule as v1: every claim is a finding with a source URL and a quote that must be on the
page. Opportunities and Fit Check read the other agents' findings instead of the web, and must
cite them. Uploaded documents only go to open-weight providers (``private=True``).
"""

from __future__ import annotations

import asyncio
import html
import re
import time
from datetime import date
from typing import Any

import httpx

from app.engine import reader
from app.engine.evidence import Evidence, _norm, extract, gather
from app.engine.router import BudgetExhausted, QuotaExhausted, Router
from app.schemas import Brief, FindingIn, Source
from app.tiers import Tier

CONF_WEIGHT = {"high": 3, "medium": 2, "low": 1}


def _sources_block(evidence: list[Evidence]) -> str:
    return "\n\n".join(
        f"[{i}] {e.title} ({e.url}) {e.date}\n" + "\n...\n".join(e.passages) for i, e in enumerate(evidence, 1)
    )


def _json_list(comp: Any, key: str) -> list:
    try:
        data = comp.json()
    except ValueError:
        return []
    value = data.get(key, []) if isinstance(data, dict) else data
    return value if isinstance(value, list) else []


def _mentions(text: str, name: str) -> bool:
    core = _norm(re.sub(r"\(.*?\)", "", name))
    return bool(core) and core in _norm(text)


def _to_findings(found, evidence: list[Evidence], default_kind: str) -> list[FindingIn]:
    titles = {e.url: e.title for e in evidence}
    out = []
    for f in found:
        if not f.claim:
            continue
        out.append(FindingIn(
            claim=f.claim, type=f.kind or default_kind, entity=f.entity,
            sources=[Source(url=f.url, title=titles.get(f.url, ""), quote=f.quote)],
            date_of_fact=f.year,
            confidence=f.confidence if f.confidence in CONF_WEIGHT else "medium",
            fallback_model=f.fallback_model,
        ))
    return out


# ---- Features + Pricing: one read of each competitor's pages --------------------------------
FEATURE_FIELDS = (
    '- feature: one product capability. value = a short canonical feature name, 2-5 words, Title Case '
    '(e.g. "Call Recording", "Jira Integration", "Test Case Versioning"). tag = "new" if the source calls '
    'it new, beta or recently launched, else "core". Up to 12 features.'
)
PRICING_FIELDS = (
    '- pricing_model: how it charges (per seat, per minute, usage-based, flat fee, custom quote).\n'
    '- free_tier: what is free (free plan, free trial and its length, open-source edition).\n'
    '- price_point: one plan and its price, value like "Pro: $29 per user per month".\n'
    '- enterprise_plan: what the enterprise or custom plan adds.'
)
DEEP_DIVE_SYSTEM = """You read one company's web pages for a product manager, using only the numbered sources.
Return JSON {{"facts": [{{"field": "<field>", "value": "...", "tag": "", "source": <source number>,
"quote": "<exact 5-30 word quote from that source>"}}]}}.
Fields:
{fields}
Rules: copy quotes verbatim. Skip anything no source states. Never guess a price. Only facts about
{name}, not about other companies on the page."""

PRICING_LABEL = {"pricing_model": "pricing model", "free_tier": "free tier", "price_point": "price",
                 "enterprise_plan": "enterprise plan"}


async def deep_dive(
    router: Router, brief: Brief, jobs: list[tuple[dict[str, Any], set[str]]], tier: Tier, on_progress
) -> dict[str, list[FindingIn]]:
    """jobs: (competitor, {"features", "pricing"}). Returns findings per module."""
    out: dict[str, list[FindingIn]] = {"features": [], "pricing": []}
    sem = asyncio.Semaphore(5)

    async def one(comp: dict[str, Any], want: set[str]) -> None:
        name = str(comp.get("name", "")).strip()
        if not name or router.research_should_stop:
            return
        queries = []
        if "pricing" in want:
            queries.append(f'"{name}" pricing plans')
        if "features" in want:
            queries.append(f'"{name}" features {brief.segment or brief.industry}')
        label = " and ".join(sorted(want))
        async with sem:
            for mod in want:
                await on_progress(mod, f"Reading {name}'s {mod} pages")
            evidence = await gather(f"{name} {' '.join(want)} plans price capabilities", queries,
                                    pages=2 + len(queries))
            site = str(comp.get("website") or "")
            domain = site.split("//")[-1].split("/")[0].removeprefix("www.")
            evidence = [e for e in evidence if (domain and domain in e.url) or _mentions(e.page_text, name)]
            if not evidence:
                for mod in want:
                    await on_progress(mod, f"{name}: no {mod} pages found")
                return
            fields = "\n".join(([FEATURE_FIELDS] if "features" in want else []) + ([PRICING_FIELDS] if "pricing" in want else []))
            try:
                comp_out = await router.complete(
                    agent=f"{label.replace(' and ', '+')}/{_norm(name).replace(' ', '-')[:50]}",
                    system=DEEP_DIVE_SYSTEM.format(fields=fields, name=name),
                    user=f"Company: {name} ({site or 'website unknown'}), in {brief.industry}\n\n{_sources_block(evidence)}",
                    role="fast", max_tokens=1_800, json_mode=True,
                )
            except (QuotaExhausted, BudgetExhausted):
                return
        kept = {"features": 0, "pricing": 0}
        seen_features: set[str] = set()
        for fact in _json_list(comp_out, "facts"):
            if not isinstance(fact, dict):
                continue
            field, value = str(fact.get("field", "")), str(fact.get("value", "")).strip()
            try:
                ev = evidence[int(fact.get("source", 0)) - 1]
            except (ValueError, IndexError, TypeError):
                continue
            quote = str(fact.get("quote", "")).strip()
            if not value or not quote or _norm(quote) not in _norm(ev.page_text) or len(value) > 160:
                continue
            src = [Source(url=ev.url, title=ev.title, quote=quote)]
            if field == "feature" and "features" in want:
                key = _norm(value)
                if key in seen_features:
                    continue
                seen_features.add(key)
                tag = "new" if str(fact.get("tag", "")).lower() == "new" else "core"
                out["features"].append(FindingIn(
                    claim=f"{name}: {value}", type="feature_new" if tag == "new" else "feature", entity=name,
                    sources=src, confidence="high" if domain and domain in ev.url else "medium",
                    fallback_model=comp_out.fallback,
                ))
                kept["features"] += 1
            elif field in PRICING_LABEL and "pricing" in want:
                if field == "price_point" and not re.search(r"\d|free", value, re.I):
                    continue
                out["pricing"].append(FindingIn(
                    claim=f"{name} {PRICING_LABEL[field]}: {value}", type=field, entity=name, sources=src,
                    confidence="high" if domain and domain in ev.url else "medium",
                    fallback_model=comp_out.fallback,
                ))
                kept["pricing"] += 1
        for mod in want:
            await on_progress(mod, f"{name}: {kept[mod]} verified {mod} facts", findings=kept[mod])

    await asyncio.gather(*(one(c, w) for c, w in jobs))
    return out


# ---- Customers (voice of customer) ----------------------------------------------------------
_HN_NOISE = re.compile(r"who is hiring|who wants to be hired|freelancer\? seeking|seeking freelancer", re.I)


async def hn_comments(query: str, n: int = 8, days: int = 730) -> list[Evidence]:
    """Hacker News comments via the free Algolia API: no key, no search credits."""
    since = int(time.time()) - days * 86_400
    try:
        async with httpx.AsyncClient(timeout=20, headers={"User-Agent": reader.UA}) as c:
            r = await c.get("https://hn.algolia.com/api/v1/search", params={
                "query": query, "tags": "comment", "hitsPerPage": n * 2, "numericFilters": f"created_at_i>{since}"})
            r.raise_for_status()
            hits = r.json().get("hits", [])
    except (httpx.HTTPError, ValueError):
        return []
    out = []
    for h in hits:
        if _HN_NOISE.search(h.get("story_title") or ""):
            continue  # job threads mention every tool and say nothing about it
        raw = h.get("comment_text") or ""
        text = html.unescape(re.sub(r"<[^>]+>", " ", raw.replace("<p>", "\n")))
        text = re.sub(r"[ \t]+", " ", text).strip()
        if len(text) < 80:
            continue
        out.append(Evidence(
            url=f"https://news.ycombinator.com/item?id={h.get('objectID')}",
            title=f"Hacker News comment on \"{h.get('story_title') or 'a thread'}\"",
            date=str(h.get("created_at", ""))[:10], passages=[text[:1_500]], page_text=text,
        ))
        if len(out) >= n:
            break
    return out


def _industry_words(brief: Brief) -> set[str]:
    from app.engine.modules import _industry_terms

    return _industry_terms(brief)


def _relevant(f: FindingIn, words: set[str], names: list[str]) -> bool:
    """About this industry or one of its competitors, not a neighbouring market."""
    text = f"{f.entity} {f.claim} {f.sources[0].quote if f.sources else ''}".lower()
    if any(n and n.lower() in text for n in names):
        return True
    return any(w in text for w in words)


async def customers(router: Router, brief: Brief, tier: Tier, on_progress, competitors: list[str] | None = None) -> list[FindingIn]:
    """Voice of customer. With a competitor list (stage 2) it listens for those products by name,
    which finds far more real user talk than the category name alone."""
    agent = "customers"
    industry = brief.segment or brief.industry
    names = list(dict.fromkeys([*brief.known_competitors, *(competitors or [])]))[:4]
    await on_progress(agent, "Listening to customers on Hacker News, Reddit and review sites")
    web_queries = [f"{n} reviews pros cons complaints" for n in names[: max(1, tier.voice_queries - 1)]]
    web_queries += [f"{industry} reddit which tool do you use frustrations", f"{industry} users complain switched from"]
    web_queries = web_queries[: tier.voice_queries + 1]
    hn_queries = names[:3] or [industry]
    question = f"{industry} customer pain points, complaints, praise, unmet needs, jobs to be done, reasons to switch"
    web, *hn = await asyncio.gather(
        gather(question, web_queries, pages=len(web_queries) * 2),
        *(hn_comments(q, n=5) for q in hn_queries),
    )
    seen = set()
    evidence = []
    for ev in web + [e for batch in hn for e in batch]:
        if ev.url not in seen:
            seen.add(ev.url)
            evidence.append(ev)
    evidence = evidence[:18]
    await on_progress(agent, f"Extracting customer voice from {len(evidence)} sources")
    found = await extract(
        router, agent=agent,
        question=question + f". Only about {industry} products" + (f" such as {', '.join(names)}" if names else "")
        + "; skip anything about other kinds of software. Set entity to the product the customer talks about, if any.",
        kinds="pain, complaint, praise, wish, job_to_be_done, switching_reason",
        evidence=evidence, max_findings=18,
    )
    words = _industry_words(brief)
    out, per_page = [], {}
    for f in _to_findings(found, evidence, "pain"):
        url = f.sources[0].url
        if not _relevant(f, words, names) or per_page.get(url, 0) >= 4:
            continue  # one review page shouldn't speak for the whole market
        per_page[url] = per_page.get(url, 0) + 1
        out.append(f)
    await on_progress(agent, f"{len(out)} verified quotes and themes", findings=len(out))
    return out


# ---- News (trends and moves) -----------------------------------------------------------------
async def news(router: Router, brief: Brief, tier: Tier, on_progress, competitors: list[str] | None = None) -> list[FindingIn]:
    agent = "news"
    industry = brief.segment or brief.industry
    year = date.today().year
    names = list(dict.fromkeys([*brief.known_competitors, *(competitors or [])]))[:6]
    await on_progress(agent, "Scanning the last 12 months of news")
    # Search by competitor name first: Tavily's news mode and category queries mostly return
    # general startup roundups, while "<company> news <year>" finds the company's own moves.
    queries = [f"{n} news {year}" for n in names[: tier.news_queries]]
    queries += [f"{industry} funding acquisition {year}", f"{industry} new product launch {year}"]
    question = f"{industry} funding rounds, acquisitions, product launches, partnerships, regulation: who, what, when"
    evidence = await gather(question, queries, pages=len(queries) * 2)
    from app.engine.modules import _about_industry

    words = _industry_words(brief)
    evidence = [e for e in evidence if _about_industry(e.page_text, words, [])]  # "Xray" the stock ticker isn't news here
    await on_progress(agent, f"Extracting dated events from {len(evidence)} articles")
    found = await extract(
        router, agent=agent,
        question=question + f". Only events about {industry} companies" + (f" (e.g. {', '.join(names)})" if names else "")
        + "; skip general startup news from other markets. Every finding needs its date (month and year) in 'year'.",
        kinds="funding, acquisition, launch, partnership, leadership, regulation",
        evidence=evidence, max_findings=18,
    )
    out = []
    for f in _to_findings(found, evidence, "launch"):
        if not _relevant(f, words, names):
            continue
        years = [int(y) for y in re.findall(r"\b(20\d\d)\b", f.date_of_fact)]
        if years and max(years) < year - 1:
            continue  # older than the window the tab promises
        out.append(f)
    await on_progress(agent, f"{len(out)} dated events", findings=len(out))
    return out


# ---- Tables built in code from cited findings ------------------------------------------------
_MONTHS = {m: i for i, m in enumerate(
    "jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}


def date_key(text: str) -> tuple[int, int, int]:
    """Sort key for a loose date ("March 2026", "2026-03-04", "Q2 2026"); unknown sorts last."""
    t = text.lower()
    m = re.search(r"(20\d\d)-(\d\d)(?:-(\d\d))?", t)
    if m:
        return int(m.group(1)), int(m.group(2)), int(m.group(3) or 0)
    y = re.search(r"\b(20\d\d)\b", t)
    if not y:
        return 0, 0, 0
    month = next((n for k, n in _MONTHS.items() if re.search(rf"\b{k}", t)), 0)
    q = re.search(r"\bq([1-4])\b", t)
    if not month and q:
        month = int(q.group(1)) * 3
    d = re.search(r"\b([0-3]?\d)(?:st|nd|rd|th)?\b(?!\d)", t.replace(y.group(1), ""))
    return int(y.group(1)), month, int(d.group(1)) if d and month and 0 < int(d.group(1)) < 32 else 0


def timeline(findings: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = [f for f in findings if f.get("module") == "news"]
    rows.sort(key=lambda f: date_key(f.get("date_of_fact", "")), reverse=True)
    return [{"date": f.get("date_of_fact") or "undated", "type": f["type"], "entity": f.get("entity", ""),
             "event": f["claim"], "ref": f["ref"], "fallback_model": f.get("fallback_model", False)} for f in rows]


def voice_of_customer(findings: list[dict[str, Any]]) -> list[dict[str, Any]]:
    order = ["pain", "complaint", "switching_reason", "wish", "job_to_be_done", "praise"]
    rows = [f for f in findings if f.get("module") == "customers"]
    rows.sort(key=lambda f: (order.index(f["type"]) if f["type"] in order else 99, -CONF_WEIGHT.get(f["confidence"], 2)))
    return [{"type": f["type"], "entity": f.get("entity", ""), "claim": f["claim"],
             "quote": (f.get("sources") or [{}])[0].get("quote", ""), "url": (f.get("sources") or [{}])[0].get("url", ""),
             "ref": f["ref"], "fallback_model": f.get("fallback_model", False)} for f in rows]


def pricing_table(findings: list[dict[str, Any]], competitors: list[str]) -> list[dict[str, Any]]:
    rows = []
    mine = [f for f in findings if f.get("module") == "pricing"]
    names = list(dict.fromkeys([*competitors, *(f["entity"] for f in mine)]))
    for name in names:
        facts = [f for f in mine if f.get("entity") == name]
        if not facts:
            continue
        def vals(kind: str) -> list[str]:
            return [f["claim"].split(": ", 1)[-1] for f in facts if f["type"] == kind]
        rows.append({
            "competitor": name,
            "model": "; ".join(vals("pricing_model")[:2]) or "unknown",
            "free_tier": "; ".join(vals("free_tier")[:2]) or "unknown",
            "plans": vals("price_point")[:5],
            "enterprise": "; ".join(vals("enterprise_plan")[:1]),
            "citations": [f["ref"] for f in facts][:6],
            "fallback_model": any(f.get("fallback_model") for f in facts),
        })
    return rows


def _feature_key(name: str) -> str:
    words = [w.rstrip("s") if len(w) > 3 else w for w in _norm(name).split()]
    return " ".join(w for w in words if w not in ("support", "capability", "feature", "tool", "the", "and"))


CLUSTER_SYSTEM = """You group product feature names that mean the same capability.
Return JSON {"groups": [{"name": "<canonical Title Case name, 2-5 words>", "members": ["<exact input name>", ...]}]}.
Every input name appears in exactly one group. Merge only true synonyms or near-duplicates."""


async def cluster_features(router: Router, names: list[str]) -> dict[str, str]:
    """Map each raw feature name to a canonical one with one small model call (falls back to
    plain normalisation if the call fails)."""
    by_key: dict[str, str] = {}
    for n in names:
        by_key.setdefault(_feature_key(n), n)
    mapping = {n: by_key[_feature_key(n)] for n in names}
    uniq = sorted(set(mapping.values()))
    if len(uniq) < 6:
        return mapping
    try:
        comp = await router.complete(agent="features/cluster", system=CLUSTER_SYSTEM, role="fast",
                                     user="Feature names:\n" + "\n".join(uniq[:150]),
                                     max_tokens=2_500, json_mode=True, synthesis=True)
    except (QuotaExhausted, BudgetExhausted):
        return mapping
    canon: dict[str, str] = {}
    for g in _json_list(comp, "groups"):
        if isinstance(g, dict) and g.get("name"):
            for m in g.get("members") or []:
                canon[str(m)] = str(g["name"])[:60]
    return {n: canon.get(v, v) for n, v in mapping.items()}


def feature_matrix(findings: list[dict[str, Any]], mapping: dict[str, str] | None = None) -> dict[str, Any]:
    """Rows = features, columns = competitors, each cell the finding that shows it.
    Tags: table stakes (half or more of the profiled field has it), differentiator (one or two),
    emerging (described as new or beta), common (the rest)."""
    mine = [f for f in findings if f.get("module") == "features" and f["type"] in ("feature", "feature_new")]
    mapping = mapping or {}
    competitors = list(dict.fromkeys(f["entity"] for f in mine))
    rows: dict[str, dict[str, Any]] = {}
    for f in mine:
        raw = f["claim"].split(": ", 1)[-1]
        name = mapping.get(raw) or raw
        key = _feature_key(name)
        row = rows.setdefault(key, {"feature": name, "cells": {}, "new": False, "fallback_model": False})
        row["cells"].setdefault(f["entity"], f["ref"])
        row["new"] |= f["type"] == "feature_new"
        row["fallback_model"] |= bool(f.get("fallback_model"))
    n = max(1, len(competitors))
    out = []
    for row in rows.values():
        cov = len(row["cells"])
        if n >= 3 and cov >= max(2, n / 2):
            tag = "table stakes"
        elif row["new"]:
            tag = "emerging"
        elif cov <= 2 and n >= 4:
            tag = "differentiator"
        else:
            tag = "common"
        out.append({"feature": row["feature"], "tag": tag, "coverage": cov, "cells": row["cells"],
                    "fallback_model": row["fallback_model"]})
    out.sort(key=lambda r: (-r["coverage"], r["feature"]))
    return {"competitors": competitors, "rows": out[:60]}


async def _complete_json(router: Router, key: str, **kw: Any) -> tuple[Any, Any]:
    """A synthesis call that must return JSON: if the answer is cut off or malformed (reasoning
    models sometimes spend the output budget thinking), ask once more with a bigger budget."""
    comp = await router.complete(**kw)
    try:
        data = comp.json()
        if isinstance(data, dict) and data.get(key) not in (None, "", []):
            return data, comp
    except ValueError:
        pass
    kw = {**kw, "max_tokens": int(kw.get("max_tokens", 2_000) * 1.6)}
    comp = await router.complete(**kw)
    try:
        data = comp.json()
    except ValueError:
        data = {}
    return (data if isinstance(data, dict) else {}), comp


# ---- Opportunities -------------------------------------------------------------------------
OPP_SYSTEM = """You find gaps and opportunities for a product manager, using only the findings given
(ids like F12){docs}. Look for: segments competitors underserve, pains no one solves well,
features only one or two players have, pricing gaps, and shifts that make something possible now.
Return JSON {{"opportunities": [{{"title": "<short>", "type": "underserved_segment|feature_gap|pricing_gap|positioning|timing",
"description": "<2-3 sentences>", "why_now": "<1 sentence>", "evidence": ["F12", ...], "risks": "<1 sentence>"}}]}}.
List 4-7, strongest first. Each must cite at least two findings that really support it. Never invent facts."""


def _line(f: dict[str, Any]) -> str:
    when = f" ({f['date_of_fact']})" if f.get("date_of_fact") else ""
    return f"{f['ref']} | {f['module']}/{f['type']} | {f['claim']}{when} | conf={f['confidence']}"


def pick_findings(findings: list[dict[str, Any]], per_module: int = 25, limit: int = 160) -> list[dict[str, Any]]:
    """A balanced slice: the best-supported findings of each module, so no tab crowds out the rest."""
    by_mod: dict[str, list[dict[str, Any]]] = {}
    for f in findings:
        by_mod.setdefault(f["module"], []).append(f)
    out = []
    for rows in by_mod.values():
        rows = sorted(rows, key=lambda f: -CONF_WEIGHT.get(f["confidence"], 2))
        out.extend(rows[:per_module])
    order = {f["ref"]: i for i, f in enumerate(findings)}
    return sorted(out, key=lambda f: order[f["ref"]])[:limit]


def _doc_block(passages: list[tuple[str, str]]) -> str:
    return "\n\n".join(f"D{i} ({name}): {text}" for i, (name, text) in enumerate(passages, 1))


def bracket_refs(text: str) -> str:
    """Models write "(F13, F23)" or a bare F13 in prose; the report links [F13][F23]."""
    text = re.sub(r"\(\s*(F\d+(?:\s*[,;]\s*F\d+)*)\s*\)", lambda m: "".join(f"[{x.strip()}]" for x in re.split(r"[,;]", m.group(1))), text)
    return re.sub(r"(?<![\[\w])(F\d+)(?![\]\w])", r"[\1]", text)


def score_opportunity(refs: list[str], by_ref: dict[str, dict[str, Any]], doc_refs: int = 0) -> tuple[int, str]:
    pts = sum(CONF_WEIGHT.get(by_ref[r]["confidence"], 2) for r in refs) + doc_refs
    modules = {by_ref[r]["module"] for r in refs}
    pts += 2 * (len(modules) - 1)  # evidence from several agents agreeing is stronger
    label = "strong" if pts >= 10 else "moderate" if pts >= 6 else "thin"
    return pts, label


async def opportunities(
    router: Router, brief: Brief, findings: list[dict[str, Any]], docs: list[tuple[str, str]]
) -> dict[str, Any]:
    by_ref = {f["ref"]: f for f in findings}
    picked = pick_findings(findings)
    passages = []
    if docs:
        from app.documents import doc_passages

        passages = doc_passages(docs, f"{brief.industry} strategy goals customers gaps roadmap", budget_chars=4_000)
    data, comp = await _complete_json(
        router, "opportunities",
        agent="opportunities", synthesis=True, role="strong", max_tokens=3_000, json_mode=True,
        private=bool(passages),
        system=OPP_SYSTEM.format(docs=", and the user's own document passages (ids D1, D2...)" if passages else ""),
        user=f"{brief.as_prompt()}\n\nFindings:\n" + "\n".join(_line(f) for f in picked)
        + (f"\n\nUser's documents:\n{_doc_block(passages)}" if passages else ""),
    )
    items = []
    for o in data.get("opportunities") or []:
        if not isinstance(o, dict) or not o.get("title"):
            continue
        cited = [str(r).strip("[] ") for r in (o.get("evidence") or [])]
        refs = list(dict.fromkeys(r for r in cited if r in by_ref))
        doc_refs = len({r for r in cited if re.fullmatch(r"D\d+", r) and int(r[1:]) <= len(passages)})
        if len(refs) + doc_refs < 2 or not refs:
            continue  # an opportunity needs evidence from the findings
        score, label = score_opportunity(refs, by_ref, doc_refs)
        items.append({
            "title": str(o["title"])[:140], "type": str(o.get("type", "")),
            "description": bracket_refs(str(o.get("description", ""))), "why_now": bracket_refs(str(o.get("why_now", ""))),
            "risks": bracket_refs(str(o.get("risks", ""))), "evidence": refs, "doc_refs": doc_refs,
            "score": score, "strength": label,
            "fallback_model": comp.fallback or any(by_ref[r].get("fallback_model") for r in refs),
        })
    items.sort(key=lambda o: -o["score"])
    return {"items": items, "documents_used": sorted({n for n, _ in passages})}


def opportunities_md(data: dict[str, Any]) -> str:
    if not data.get("items"):
        return "No opportunity had enough evidence behind it in this run. A deeper run, or more agents, gives this tab more to work with."
    out = ["Each idea cites the findings behind it. Strength counts how many findings support it, how confident they are, "
           "and whether several agents agree."]
    for i, o in enumerate(data["items"], 1):
        cites = "".join(f"[{r}]" for r in o["evidence"])
        docs = f" Also backed by {o['doc_refs']} passage(s) of your documents." if o.get("doc_refs") else ""
        out.append(f"### {i}. {o['title']}\n\n**{o['strength'].title()} evidence** · {o['type'].replace('_', ' ')}\n\n"
                   f"{o['description']} {cites}{docs}\n\n**Why now:** {o['why_now']}\n\n**Risk:** {o['risks']}")
    return "\n\n".join(out)


# ---- Fit Check -------------------------------------------------------------------------------
FIT_SYSTEM = """You compare the user's own product with its market for a product manager. Use only:
the product details, passages from the product's site or the user's documents (ids D1, D2...), and
the market findings (ids F1, F2...). Cite inline as [F12] or [D2].
Return JSON {"position_md": "<3-5 sentences: where the product sits against the field, cited>",
"strengths": [{"point": "...", "refs": ["F3", "D1"]}], "gaps": [{"feature": "...", "who_has": ["<competitor>"], "refs": ["F7"]}],
"positioning_md": "<a sharper positioning angle, 2-4 sentences, cited>", "questions": ["<what to validate next>"]}.
Only list a gap when the passages don't show the product has it. Never invent facts about the product."""


async def fit_check(
    router: Router, brief: Brief, findings: list[dict[str, Any]], docs: list[tuple[str, str]],
    matrix: dict[str, Any] | None,
) -> dict[str, Any]:
    from app.documents import doc_passages

    sources: list[tuple[str, str]] = []
    if brief.product_url:
        url = brief.product_url if brief.product_url.startswith("http") else f"https://{brief.product_url}"
        page = await reader.read(url)
        if page is not None:
            sources.append((url, page.text))
    if brief.product_description:
        sources.append(("your description", brief.product_description))
    question = f"{brief.product_name} product features capabilities customers pricing positioning differentiation"
    passages = doc_passages(sources + docs, question, budget_chars=6_000) if (sources or docs) else []
    product_text = " ".join(t for _, t in passages).lower()
    hints = []
    for row in (matrix or {}).get("rows", [])[:40]:
        if row["tag"] in ("table stakes", "emerging"):
            have = _feature_key(row["feature"]) in _feature_key(product_text) if product_text else False
            hints.append(f"- {row['feature']} ({row['tag']}, {row['coverage']} competitors){' - mentioned in passages' if have else ''}")
    data, comp = await _complete_json(
        router, "position_md",
        agent="fit_check", synthesis=True, role="strong", max_tokens=2_500, json_mode=True,
        private=bool(docs),  # uploaded documents never go to the closed-weight fallback
        system=FIT_SYSTEM,
        user=(f"{brief.as_prompt()}\nProduct name: {brief.product_name or 'not given'}\n\n"
              f"Product passages:\n{_doc_block(passages) or 'none'}\n\n"
              + (f"Features that matter in this market:\n" + "\n".join(hints) + "\n\n" if hints else "")
              + "Findings:\n" + "\n".join(_line(f) for f in pick_findings(findings, per_module=15, limit=110))),
    )
    names = [n for n, _ in passages]
    return {
        "position_md": bracket_refs(str(data.get("position_md", ""))),
        "positioning_md": bracket_refs(str(data.get("positioning_md", ""))),
        "strengths": [s for s in data.get("strengths", []) if isinstance(s, dict)][:6],
        "gaps": [g for g in data.get("gaps", []) if isinstance(g, dict)][:8],
        "questions": [str(q) for q in data.get("questions", [])][:5],
        "passage_sources": names,
        "fallback_model": comp.fallback,
    }


def _doc_cites(text: str, names: list[str]) -> str:
    def sub(m: re.Match[str]) -> str:
        i = int(m.group(1))
        return f" _(source: {names[i - 1]})_" if 0 < i <= len(names) else ""
    return re.sub(r"\[D(\d+)\]", sub, text)


def fit_check_md(data: dict[str, Any]) -> str:
    names = data.get("passage_sources", [])
    def refs(rs: list) -> str:
        return "".join(f"[{r}]" for r in rs if isinstance(r, str) and re.fullmatch(r"F\d+", r)) + "".join(
            f"[{r}]" for r in rs if isinstance(r, str) and re.fullmatch(r"D\d+", r))
    out = ["## Where you sit", _doc_cites(data.get("position_md") or "_Not enough about your product to place it._", names)]
    if data.get("strengths"):
        out.append("## What you already do well")
        out.append("\n".join(f"- {s.get('point', '')} {_doc_cites(refs(s.get('refs') or []), names)}" for s in data["strengths"]))
    if data.get("gaps"):
        out.append("## Gaps against the field")
        out.append("| Feature | Who has it | Evidence |\n|---|---|---|\n" + "\n".join(
            f"| {g.get('feature', '')} | {', '.join(map(str, g.get('who_has') or []))} | {refs(g.get('refs') or [])} |"
            for g in data["gaps"]))
    if data.get("positioning_md"):
        out.append("## A positioning angle")
        out.append(_doc_cites(data["positioning_md"], names))
    if data.get("questions"):
        out.append("## Validate next")
        out.append("\n".join(f"- {q}" for q in data["questions"]))
    if names:
        out.append(f"_Read from: {', '.join(dict.fromkeys(names))}. Your documents stay in your workspace and were only sent to open-weight models._")
    return "\n\n".join(out)


__all__ = [
    "customers", "news", "deep_dive", "opportunities", "fit_check", "feature_matrix", "cluster_features",
    "pricing_table", "timeline", "voice_of_customer", "opportunities_md", "fit_check_md",
]
