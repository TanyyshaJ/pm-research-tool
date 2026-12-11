"""The research modules on the free engine: scout, market research, competitors, report.

Every module gathers evidence with free search and our own page reader, asks a free model
to extract findings, and keeps only findings whose quote is really on the cited page.
Findings written by a closed-weight fallback model carry ``fallback_model=True`` so the
report can show a caution label next to them.
"""

from __future__ import annotations

import asyncio
import re
from collections.abc import Awaitable, Callable
from typing import Any

from app.engine.evidence import Evidence, _norm, extract, gather
from app.engine.router import QuotaExhausted, Router
from app.schemas import Brief, FindingIn, Source
from app.tiers import Tier

Progress = Callable[..., Awaitable[None]]

CAUTION = (
    "> **Caution:** parts of this section come from a fallback model (Gemini, not open-weight). "
    "Findings marked *fallback model* should be checked against their sources before you rely on them."
)

# Revenue-estimate and contact-data sites guess numbers; they are not evidence of funding.
UNTRUSTED_FUNDING_HOSTS = (
    "prospeo.io", "getleadwave.io", "growjo.com", "zoominfo.com", "rocketreach.co", "leadiq.com",
    "owler.com", "apollo.io", "signalhire.com", "contactout.com", "kona-equity.com", "defillama.com",
    "latka.com", "getlatka.com", "6sense.com", "datanyze.com", "companiesmarketcap.com/private",
)


def _sources_block(evidence: list[Evidence]) -> str:
    return "\n\n".join(
        f"[{i}] {e.title} ({e.url}) {e.date}\n" + "\n...\n".join(e.passages) for i, e in enumerate(evidence, 1)
    )


def _json(comp: Any, key: str) -> list:
    try:
        data = comp.json()
    except ValueError:
        return []
    value = data.get(key, []) if isinstance(data, dict) else data
    return value if isinstance(value, list) else []


# Words too common to tell one industry from another.
GENERIC = set(
    "management platform platforms software solution solutions service services customer customers "
    "tool tools tools app apps company companies business enterprise market system systems based "
    "online cloud data digital product products agent agents "
    "for and the with of in on to from by via".split()
)


def _industry_terms(brief: Brief) -> set[str]:
    words = re.findall(r"[a-z0-9]+", f"{brief.industry} {brief.segment}".lower())
    distinctive = {w.rstrip("s") for w in words if len(w) > 2 and w not in GENERIC}
    return distinctive or {w for w in words if len(w) > 3}


def _tokens(name: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", name.lower()) if len(w) > 2 and w not in GENERIC and w not in ("by", "the", "inc", "test")}


def _same_company(a: str, b: str) -> bool:
    """'Tricentis qTest' and 'qTest by QASymphony' share a distinctive word: treat as one."""
    ta, tb = _tokens(a), _tokens(b)
    return _norm(a) == _norm(b) or bool(ta and tb and ta & tb)


def _about_industry(text: str, terms: set[str], extra: list[str]) -> bool:
    """A page is about this company in this industry if it names its product or site, or
    mentions the industry's distinctive words."""
    low = text.lower()
    if any(x and x.lower() in low for x in extra):
        return True
    hits = sum(1 for t in terms if t in low)
    return hits >= min(2, len(terms))


def _mentions(text: str, name: str) -> bool:
    core = _norm(re.sub(r"\(.*?\)", "", name))
    return bool(core) and core in _norm(text)


# ---- Industry Scout (intake chips) -----------------------------------------------------
SCOUT_SYSTEM = """You map an industry for a product manager so they can pick a focus in one tap.
Use only the sources given. Return JSON {"industry": "...", "summary": "<2 sentences>",
"segments": [4-7 concrete sub-markets], "buyer_types": [3-6], "use_cases": [3-6],
"notable_players": [{"name": "...", "description": "<one line>"}] (4-8)}."""


async def scout(router: Router, industry: str) -> dict[str, Any]:
    evidence = await gather(
        f"{industry} market segments companies buyers use cases",
        [f"{industry} market segments", f"{industry} leading companies", f"{industry} use cases"],
        pages=5,
    )
    comp = await router.complete(
        agent="industry_scout",
        system=SCOUT_SYSTEM,
        user=f"Industry: {industry}\n\n{_sources_block(evidence)}",
        role="fast",
        max_tokens=1_500,
        json_mode=True,
        synthesis=True,
    )
    try:
        scan = comp.json()
    except ValueError:
        scan = {}
    scan = scan if isinstance(scan, dict) else {}
    return {
        "industry": scan.get("industry") or industry,
        "summary": scan.get("summary", ""),
        "segments": scan.get("segments", [])[:7],
        "buyer_types": scan.get("buyer_types", [])[:6],
        "use_cases": scan.get("use_cases", [])[:6],
        "notable_players": [p for p in scan.get("notable_players", []) if isinstance(p, dict)][:8],
        "fallback_model": comp.fallback,
    }


# ---- Market research --------------------------------------------------------------------
async def market_research(router: Router, brief: Brief, tier: Tier, on_progress: Progress) -> list[FindingIn]:
    agent = "market_research"
    industry = brief.segment or brief.industry
    await on_progress(agent, "Planning searches")
    plan = await router.complete(
        agent=agent,
        system='You plan web searches for market research. Return JSON {"queries": [..]}.',
        user=(
            f"{brief.as_prompt()}\n\nWrite {tier.market_queries} search queries that find: market size "
            "(TAM) with year, CAGR or growth forecasts, growth drivers, key segments, regional split, "
            "regulation, and recent trends. Include analyst report press releases."
        ),
        role="fast",
        max_tokens=600,
        json_mode=True,
    )
    queries = [str(q) for q in _json(plan, "queries")][: tier.market_queries] or [
        f"{industry} market size", f"{industry} market CAGR forecast", f"{industry} market trends",
    ]
    question = f"{industry} market size, growth rate, drivers, segments, regions, regulation, trends"
    await on_progress(agent, f"Reading sources for {len(queries)} searches")
    evidence = await gather(question, queries, pages=tier.market_pages, hard=True)
    await on_progress(agent, f"Extracting facts from {len(evidence)} pages")
    found = await extract(
        router,
        agent=agent,
        question=question,
        kinds="market_size, growth_rate, driver, segment, region, regulation, trend",
        evidence=evidence,
        max_findings=20,
    )
    titles = {e.url: e.title for e in evidence}
    out = [
        FindingIn(
            claim=f.claim,
            type=f.kind or "trend",
            entity=f.entity,
            sources=[Source(url=f.url, title=titles.get(f.url, ""), quote=f.quote)],
            date_of_fact=f.year,
            confidence=f.confidence if f.confidence in ("high", "medium", "low") else "medium",
            fallback_model=f.fallback_model,
        )
        for f in found
        if f.claim
    ]
    await on_progress(agent, f"{len(out)} verified findings", findings=len(out))
    return out


# ---- Competitors --------------------------------------------------------------------------
DISCOVER_SYSTEM = """You list companies competing in an industry, from the given sources only.
Return JSON {"competitors": [{"name": "<company or product name only>", "website": "<domain or ''>",
"kind": "direct|indirect|emerging", "star_product": "...", "why": "<one line>",
"open_source": <true if it is a free open-source project rather than a company>,
"parent_company": "<owner if it is a product of a larger company, else ''>",
"source": <source number>, "quote": "<exact 5-25 word quote from that source naming it>"}]}.
Direct = same product for the same buyer; indirect = a different approach to the same need;
emerging = young, fast-growing. Only include real competitors in THIS industry. No duplicates."""


async def discover_competitors(router: Router, brief: Brief, tier: Tier, on_progress: Progress) -> list[dict[str, Any]]:
    agent = "competitors/discovery"
    industry = brief.segment or brief.industry
    await on_progress("competitors", "Finding competitors")
    found: dict[str, dict[str, Any]] = {}
    for name in brief.known_competitors:
        found[name] = {"name": name, "website": "", "kind": "direct", "why": "Named by you", "source_url": ""}
    seen: set[str] = set()
    waves = [
        [f"top {industry} companies", f"{industry} startups", f"best {industry} platforms"],
        [f"{industry} alternatives", f"{industry} vendors comparison", f"{industry} key players market share"],
        [f"{industry} startup funding round", f"{industry} open source", f"{industry} enterprise vendors"],
        [f"{industry} niche players", f"{industry} market map", f"{industry} competitive landscape"],
    ]
    for i, wave in enumerate(waves[: tier.discovery_waves], 1):
        if router.research_should_stop:
            break
        evidence = await gather(f"{industry} companies competitors products", wave, pages=6, seen=seen)
        if not evidence:
            continue
        comp = await router.complete(
            agent=agent,
            system=DISCOVER_SYSTEM,
            user=f"{brief.as_prompt()}\nAlready found: {', '.join(found) or 'none'}\n\n{_sources_block(evidence)}",
            role="fast",
            max_tokens=2_500,
            json_mode=True,
        )
        new = 0
        for row in _json(comp, "competitors"):
            if not isinstance(row, dict):
                continue
            name = str(row.get("name", "")).strip()
            if not name or any(_same_company(name, n) for n in found):
                continue
            try:
                ev = evidence[int(row.get("source", 0)) - 1]
            except (ValueError, IndexError, TypeError):
                continue
            quote = str(row.get("quote", ""))
            # The company must really be named on the page that "found" it.
            if not _mentions(ev.page_text, name) or (quote and _norm(quote) not in _norm(ev.page_text)):
                continue
            found[name] = {
                "name": name,
                "website": str(row.get("website", "")),
                "kind": str(row.get("kind", "direct")),
                "star_product": str(row.get("star_product", "")),
                "why": str(row.get("why", "")),
                "open_source": bool(row.get("open_source")),
                "parent_company": str(row.get("parent_company", "")),
                "source_url": ev.url,
                "quote": quote,
                "fallback_model": comp.fallback,
            }
            new += 1
        await on_progress("competitors", f"Search wave {i}: {new} new companies ({len(found)} total)")
        if found and new < max(1, len(found) // 10):
            break  # a wave that adds under 10% new names means the list is close to complete
    return list(found.values())


PROFILE_SYSTEM = """You profile one company for a product manager, using only the numbered sources.
Return JSON {"facts": [{"field": "<field>", "value": "...", "date": "<when, or ''>",
"source": <source number>, "quote": "<exact 5-30 word quote from that source>"}]}.
Fields: star_product, valuation, market_cap, total_funding, last_round, hq, founded, pricing,
positioning, ownership.
Rules: valuation = a reported company valuation only; total_funding / last_round = money raised
from investors; revenue estimates are NOT funding or valuation, leave them out. A public company
gets market_cap. A product owned by a larger company gets ownership ("part of X") and no
valuation. Skip any field no source states. Never guess."""


MONEY_FIELDS = ("valuation", "total_funding", "last_round", "market_cap")
_PROFILE_SLUG = re.compile(r"/(?:company|companies|organization|private|profile|profiles)/([a-z0-9-]+)", re.I)
_SLUG_SUFFIXES = ("", "inc", "ai", "io", "com", "co", "hq", "labs", "app", "software", "technologies", "tech", "ltd", "llc")


def _profile_page_matches(url: str, name: str) -> bool:
    """Funding-database pages (cbinsights.com/company/micro-xray-tech) must be this company's page."""
    m = _PROFILE_SLUG.search(url)
    if not m:
        return True
    slug = m.group(1).lower().replace("-", "")
    base = re.sub(r"[^a-z0-9]", "", name.lower())
    return any(slug == base + sfx for sfx in _SLUG_SUFFIXES)


_NOT_NAME_WORDS = {"The", "A", "An", "In", "As", "On", "At", "By", "For", "With", "And", "But", "Since", "When", "Today", "Last", "This", "In", "Raised", "Series", "Seed"}
_NAME_SUFFIX_WORDS = {"AI", "Inc", "Inc.", "Ltd", "Labs", "Technologies", "Software", "HQ", "Corp", "Corp."}


def _only_inside_longer_name(quote: str, name: str) -> bool:
    """True when the quote names the company only inside a longer name ("Micro Xray Tech's")."""
    hits = list(re.finditer(rf"(?<![A-Za-z0-9]){re.escape(name)}(?![A-Za-z0-9])", quote, re.I))
    if not hits:
        return False
    def inside(m: re.Match[str]) -> bool:
        before = re.search(r"([A-Z][\w&.-]*)\s+$", quote[: m.start()])
        after = re.match(r"\s+([A-Z][\w&.'-]*)", quote[m.end():])
        return bool(before and before.group(1) not in _NOT_NAME_WORDS) or bool(
            after and after.group(1).rstrip("'s") not in _NAME_SUFFIX_WORDS and after.group(1) not in _NOT_NAME_WORDS
        )
    return all(inside(m) for m in hits)


def _trusted_for(field: str, url: str, name: str = "", value: str = "", quote: str = "") -> bool:
    if field not in MONEY_FIELDS:
        return True
    if any(h in url for h in UNTRUSTED_FUNDING_HOSTS):
        return False
    if name and not _profile_page_matches(url, name):
        return False
    if name and quote and _only_inside_longer_name(quote, name):
        return False
    if field != "last_round" and not re.search(r"[1-9]", value):
        return False  # "Raised 0", "unknown"
    return True


async def profile_competitors(
    router: Router, brief: Brief, competitors: list[dict[str, Any]], tier: Tier, on_progress: Progress
) -> list[FindingIn]:
    terms = _industry_terms(brief)
    sem = asyncio.Semaphore(6)
    out: list[FindingIn] = []

    async def one(comp: dict[str, Any]) -> None:
        name = str(comp.get("name", "")).strip()
        agent = f"competitors/{_norm(name).replace(' ', '-')[:60]}"
        # Keep discovery's evidence (where the company was found) as a cited positioning finding.
        if comp.get("source_url") and comp.get("quote"):
            out.append(FindingIn(
                claim=f"{name}: {comp.get('why') or comp.get('star_product') or 'competitor'}",
                type="positioning", entity=name,
                sources=[Source(url=comp["source_url"], quote=comp["quote"])],
                confidence="medium", fallback_model=bool(comp.get("fallback_model")),
            ))
        if comp.get("open_source"):
            return  # an open-source project has no valuation or funding to look up
        if router.research_should_stop:
            return
        async with sem:
            await on_progress("competitors", f"Profiling {name}")
            site = comp.get("website") or ""
            evidence = await gather(
                f"{name} valuation funding product pricing headquarters",
                [f'"{name}" valuation funding round', f'"{name}" {brief.industry} product pricing'],
                pages=tier.profile_pages,
                hard=True,
            )
            # Same name, different company (e.g. "Xray" the retailer): the page must name the
            # company AND talk about this industry, unless it is the company's own site.
            domain = site.split("//")[-1].split("/")[0].removeprefix("www.") if site else ""
            product = str(comp.get("star_product") or "")
            evidence = [
                e for e in evidence
                if _mentions(e.page_text, name)
                and ((domain and domain in e.url) or _about_industry(e.page_text, terms, [domain, product if product != name else ""]))
            ]
            if not evidence:
                await on_progress("competitors", f"{name}: no reliable sources found")
                return
            try:
                comp_out = await router.complete(
                    agent=agent,
                    system=PROFILE_SYSTEM,
                    user=f"Company: {name} ({site or 'website unknown'}), in {brief.industry}\n\n{_sources_block(evidence)}",
                    role="fast",
                    max_tokens=1_200,
                    json_mode=True,
                )
            except QuotaExhausted:
                await on_progress("competitors", f"{name}: skipped, free quota busy")
                return
        kept = 0
        for fact in _json(comp_out, "facts"):
            if not isinstance(fact, dict):
                continue
            field, value = str(fact.get("field", "")), str(fact.get("value", "")).strip()
            try:
                ev = evidence[int(fact.get("source", 0)) - 1]
            except (ValueError, IndexError, TypeError):
                continue
            quote = str(fact.get("quote", "")).strip()
            if not value or not quote or _norm(quote) not in _norm(ev.page_text) or not _trusted_for(field, ev.url, name, value, quote):
                continue
            out.append(FindingIn(
                claim=f"{name} {field.replace('_', ' ')}: {value}",
                type=field, entity=name,
                sources=[Source(url=ev.url, title=ev.title, quote=quote)],
                date_of_fact=str(fact.get("date", "")),
                confidence="high" if field in ("star_product", "hq", "founded") else "medium",
                fallback_model=comp_out.fallback,
            ))
            kept += 1
        await on_progress("competitors", f"{name}: {kept} verified facts", findings=kept)

    await asyncio.gather(*(one(c) for c in competitors[: tier.max_competitors]))
    return out


# ---- Report ---------------------------------------------------------------------------------
WRITE_SYSTEM = """You write one section of a product manager's research report in Markdown.
Use only the findings given; each has an id like F12. Cite inline as [F12] after the sentence it
supports. When findings disagree, show the range and say so. Never invent or compute new
numbers. Be concise: short headings, short paragraphs, tables where they help."""

MATRIX_FIELDS = ("star_product", "valuation", "market_cap", "total_funding", "last_round", "ownership",
                 "hq", "pricing", "positioning")


def _line(f: dict[str, Any]) -> str:
    when = f" ({f['date_of_fact']})" if f.get("date_of_fact") else ""
    mark = " [fallback model]" if f.get("fallback_model") else ""
    return f"{f['ref']} | {f['type']} | {f['claim']}{when} | conf={f['confidence']}{mark}"


def competitor_matrix(findings: list[dict[str, Any]], candidates: list[dict[str, Any]], approved: list[str]) -> list[dict[str, Any]]:
    """One row per competitor, every cell from a cited finding (no model call)."""
    by_name = {c.get("name"): c for c in candidates}
    rows = []
    for name in approved:
        cand = by_name.get(name, {})
        mine = [f for f in findings if f.get("module") == "competitors" and f.get("entity") == name]
        cell: dict[str, str] = {}
        cites: list[str] = []
        for f in mine:
            if f["type"] in MATRIX_FIELDS and f["type"] not in cell:
                cell[f["type"]] = f["claim"].split(": ", 1)[-1] + (f" ({f['date_of_fact']})" if f.get("date_of_fact") else "")
                cites.append(f["ref"])
        if cand.get("open_source"):
            money = "Open source (no valuation)"
        elif cand.get("parent_company") and not (cell.get("valuation") or cell.get("market_cap")):
            money = f"Part of {cand['parent_company']}"
        else:
            money = cell.get("valuation") or cell.get("market_cap") or (
                f"Raised {cell['total_funding']}" if cell.get("total_funding") else cell.get("last_round") or cell.get("ownership") or "unknown"
            )
        rows.append({
            "competitor": name,
            "kind": cand.get("kind", ""),
            "star_product": cell.get("star_product") or cand.get("star_product") or "unknown",
            "valuation": money,
            "hq": cell.get("hq", "unknown"),
            "pricing": cell.get("pricing", "unknown"),
            "positioning": cell.get("positioning") or cand.get("why") or "unknown",
            "fallback_model": any(f.get("fallback_model") for f in mine),
            "citations": cites[:4],
        })
    return rows


async def write_report(
    router: Router, brief: Brief, findings: list[dict[str, Any]], candidates: list[dict[str, Any]], approved: list[str]
) -> dict[str, Any]:
    market = [f for f in findings if f["module"] == "market_research"]
    comps = [f for f in findings if f["module"] == "competitors"]
    matrix = competitor_matrix(findings, candidates, approved)
    out: dict[str, Any] = {"title": f"{brief.segment or brief.industry}: market and competitors",
                           "market_research_md": "", "competitors_md": "", "executive_summary_md": "",
                           "competitor_matrix": matrix, "open_questions": []}

    async def section(agent: str, prompt: str, rows: list[dict[str, Any]], max_tokens: int) -> str:
        comp = await router.complete(
            agent=agent, system=WRITE_SYSTEM, synthesis=True, max_tokens=max_tokens,
            user=f"{brief.as_prompt()}\n\n{prompt}\n\nFindings:\n" + "\n".join(_line(f) for f in rows),
        )
        caution = comp.fallback or any(f.get("fallback_model") for f in rows)
        return (CAUTION + "\n\n" if caution else "") + comp.text

    jobs = {}
    if "market_research" in brief.modules:
        jobs["market_research_md"] = section(
            "report/market",
            "Section: Market. Sub-sections: Market size (a table of estimates: source, year, value, CAGR), "
            "Growth drivers, Segments and regions, Regulation, What to watch in the next 24 months.",
            market, 1_800,
        ) if len(market) >= 3 else None
    if "competitors" in brief.modules and comps:
        jobs["competitors_md"] = section(
            "report/competitors",
            "Section: Competitive landscape, 3-5 short paragraphs: who leads, how the field splits "
            "(direct / indirect / emerging), where the money is (valuations, funding), and gaps. "
            "A detailed table follows separately, so don't repeat it.",
            comps, 1_200,
        )
    results = await asyncio.gather(*(j for j in jobs.values() if j is not None))
    for key, value in zip([k for k, j in jobs.items() if j is not None], results):
        out[key] = value
    if "market_research" in brief.modules and not out["market_research_md"]:
        out["market_research_md"] = (
            f"Not enough sourced evidence was found for this market in this run ({len(market)} verified "
            "findings). Try a broader industry name or a deeper run."
        )
    summary = await router.complete(
        agent="report/summary", system=WRITE_SYSTEM, synthesis=True, max_tokens=2_000, json_mode=True,
        user=(
            f"{brief.as_prompt()}\n\nWrite the executive summary as JSON {{\"summary_md\": \"<5-8 bullets: "
            "the things the PM must know, each cited>\", \"open_questions\": [3 next questions]}}.\n\n"
            "Findings:\n" + "\n".join(_line(f) for f in findings[:80])
        ),
    )
    try:
        data = summary.json()
    except ValueError:
        data = {}  # cut-off or malformed JSON: fall through to the plain Markdown retry
    data = data if isinstance(data, dict) else {}
    body = data.get("summary_md") or data.get("summary") or data.get("executive_summary") or ""
    if isinstance(body, list):
        body = "\n".join(f"- {b}" for b in body)
    if not str(body).strip():
        # Some models answer JSON mode with the wrong keys; ask once more for plain Markdown.
        retry = await router.complete(
            agent="report/summary", system=WRITE_SYSTEM, synthesis=True, max_tokens=1_000,
            user=f"{brief.as_prompt()}\n\nWrite 5-8 Markdown bullets: what the PM must know, each cited.\n\n"
                 "Findings:\n" + "\n".join(_line(f) for f in findings[:80]),
        )
        body, summary = retry.text, retry
    data["summary_md"] = body
    caution = summary.fallback or any(f.get("fallback_model") for f in findings[:80])
    out["executive_summary_md"] = (CAUTION + "\n\n" if caution else "") + str(data.get("summary_md", ""))
    out["open_questions"] = [str(q) for q in data.get("open_questions", [])][:5]
    for key in ("market_research_md", "competitors_md", "executive_summary_md"):
        # Some models cite as 【F1】 or [F1, F3]; the web app links [F1][F3].
        text = re.sub(r"【\s*(F\d+)\s*】", r"[\1]", str(out.get(key, "")))
        out[key] = re.sub(r"\[(F\d+(?:\s*,\s*F\d+)+)\]", lambda m: "".join(f"[{x.strip()}]" for x in m.group(1).split(",")), text)
    return out
