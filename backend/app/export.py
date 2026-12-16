"""Export a finished run as one Markdown file: every tab, its tables, and numbered sources.

Built from stored reports and findings only (no model call). Citations like [F12] become
footnote-style links [12] to a Sources list at the end.
"""

from __future__ import annotations

import re
from typing import Any

ORDER = ["summary", "market_research", "competitors", "features", "customers", "pricing", "news",
         "opportunities", "fit_check"]


def _cell(v: Any) -> str:
    if isinstance(v, list):
        v = "; ".join(map(str, v))
    return str(v if v not in (None, "") else "").replace("|", "/").replace("\n", " ")


def _table(headers: list[str], rows: list[list[Any]]) -> str:
    if not rows:
        return ""
    return "\n".join(["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers),
                      *("| " + " | ".join(_cell(c) for c in r) + " |" for r in rows)])


def _cites(refs: list[str]) -> str:
    return "".join(f"[{r}]" for r in refs or [])


def tables_md(module: str, data: dict[str, Any]) -> str:
    if module == "competitors":
        m = data.get("matrix") or []
        return _table(["Competitor", "Kind", "Star product", "Valuation / funding", "HQ", "Pricing", "Sources"],
                      [[r.get("competitor"), r.get("kind"), r.get("star_product"), r.get("valuation"), r.get("hq"),
                        r.get("pricing"), _cites(r.get("citations"))] for r in m])
    if module == "features":
        fm = data.get("matrix") or {}
        comps = fm.get("competitors", [])
        return _table(["Feature", "Tag", *comps],
                      [[r["feature"], r["tag"], *(f"yes [{r['cells'][c]}]" if c in r["cells"] else "" for c in comps)]
                       for r in fm.get("rows", [])])
    if module == "pricing":
        return _table(["Competitor", "Model", "Free tier", "Plans", "Enterprise", "Sources"],
                      [[r["competitor"], r["model"], r["free_tier"], r["plans"], r.get("enterprise", ""), _cites(r["citations"])]
                       for r in data.get("table") or []])
    if module == "news":
        return _table(["Date", "Type", "Event", "Source"],
                      [[r["date"], r["type"], r["event"], f"[{r['ref']}]"] for r in data.get("timeline") or []])
    if module == "customers":
        return _table(["Theme", "About", "What they said", "Source"],
                      [[r["type"].replace("_", " "), r.get("entity") or "the market", r["claim"], f"[{r['ref']}]"]
                       for r in data.get("voices") or []])
    return ""


def run_markdown(run: dict[str, Any], reports: list[dict[str, Any]], findings: list[dict[str, Any]]) -> str:
    by_module = {r["module"]: r for r in reports}
    refs: dict[str, str] = (by_module.get("summary", {}).get("data") or {}).get("refs", {})
    by_id = {f["id"]: f for f in findings}
    num = {ref: int(ref[1:]) for ref in refs}
    brief = run.get("brief") or {}
    parts = [f"# {by_module.get('summary', {}).get('title') or brief.get('industry', 'Research report')}",
             f"_{' · '.join(x for x in [brief.get('segment'), brief.get('region'), run.get('depth')] if x)} · "
             f"{len(findings)} findings · generated with free models, every claim linked to its source_"]
    for mod in ORDER:
        r = by_module.get(mod)
        if not r:
            continue
        parts.append(f"## {'Summary' if mod == 'summary' else r['title']}")
        if r.get("markdown"):
            parts.append(re.sub(r"^(#{1,4}) ", lambda m: "#" * min(6, len(m.group(1)) + 2) + " ", r["markdown"], flags=re.M))
        t = tables_md(mod, r.get("data") or {})
        if t:
            parts.append(t)
        if mod == "summary" and (r.get("data") or {}).get("open_questions"):
            parts.append("**Worth asking next**\n\n" + "\n".join(f"- {q}" for q in r["data"]["open_questions"]))
    body = "\n\n".join(parts)
    body = re.sub(r"\[F(\d+)\]", lambda m: f"[{m.group(1)}](#source-{m.group(1)})" if f"F{m.group(1)}" in num else "", body)
    sources = ["## Sources"]
    for ref, fid in sorted(refs.items(), key=lambda kv: num[kv[0]]):
        f = by_id.get(fid)
        if not f:
            continue
        src = (f.get("sources") or [{}])[0]
        mark = " (fallback model: verify)" if f.get("fallback_model") else ""
        sources.append(f'<a id="source-{num[ref]}"></a>{num[ref]}. {f["claim"]}{mark}: [{src.get("title") or src.get("url")}]({src.get("url")})'
                       + (f' "{src["quote"]}"' if src.get("quote") else ""))
    return body + "\n\n" + "\n".join(sources) + "\n"
