"""Free engine modules: planner, competitor discovery and profile checks, matrix, budgets."""

from __future__ import annotations

import asyncio
import json

import httpx
import pytest

from app.engine import modules
from app.engine.evidence import Evidence
from app.engine.planner import build_plan
from app.engine.providers import Limits, Provider
from app.engine.router import BudgetExhausted, Router
from app.schemas import Brief
from app.tiers import TIERS


async def _no_sleep(_: float) -> None:
    return None


async def _no_progress(*a, **k) -> None:
    return None


def _router(monkeypatch, replies, **kw) -> Router:
    """A router whose single provider answers each call with the next canned JSON reply."""
    monkeypatch.setenv("T_KEY", "x")
    queue = list(replies)

    def handler(req: httpx.Request) -> httpx.Response:
        body = queue.pop(0) if queue else {}
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(body)}}],
                                         "usage": {"prompt_tokens": 1000, "completion_tokens": 200}})

    p = Provider("groq", "https://groq.test/v1", "T_KEY", {"strong": "big", "fast": "small"},
                 Limits(1000, 10_000_000, 10_000, 100_000_000))
    return Router(providers=[p], transport=httpx.MockTransport(handler), sleep=_no_sleep, **kw)


def _ev(url: str, text: str) -> Evidence:
    return Evidence(url, "Page", "", [text], text)


def test_plan_scales_with_depth_and_is_free():
    quick = build_plan(Brief(industry="xy", depth="quick"), True)
    deep = build_plan(Brief(industry="xy", depth="deep"), True)
    assert quick.estimate_tokens < deep.estimate_tokens <= deep.token_budget
    assert not build_plan(Brief(industry="xy", modules=["market_research"]), True).checkpoint


def test_router_stops_research_at_90_percent_but_lets_the_report_finish(monkeypatch):
    router = _router(monkeypatch, [{}, {}, {}], token_budget=2_500)
    asyncio.run(router.complete(agent="a", system="s", user="u"))  # 1,200 tokens
    asyncio.run(router.complete(agent="a", system="s", user="u"))  # 2,400: past 90%
    with pytest.raises(BudgetExhausted):
        asyncio.run(router.complete(agent="a", system="s", user="u"))
    asyncio.run(router.complete(agent="r", system="s", user="u", synthesis=True))  # still under 100%... 3,600 now
    with pytest.raises(BudgetExhausted):
        asyncio.run(router.complete(agent="r", system="s", user="u", synthesis=True))


def test_discovery_keeps_only_companies_named_on_their_source(monkeypatch):
    page = "Leading test management tools include TestRail and Qase, both used by QA teams."
    reply = {"competitors": [
        {"name": "TestRail", "kind": "direct", "source": 1, "quote": "include TestRail and Qase"},
        {"name": "Zephyr", "kind": "direct", "source": 1, "quote": "Zephyr is great"},  # not on the page
    ]}

    async def fake_gather(*a, **k):
        return [_ev("https://example.com/list", page)]

    monkeypatch.setattr(modules, "gather", fake_gather)
    router = _router(monkeypatch, [reply])
    tier = TIERS["quick"].__class__(**{**TIERS["quick"].__dict__, "discovery_waves": 1})
    found = asyncio.run(modules.discover_competitors(router, Brief(industry="Test management platforms"), tier, _no_progress))
    assert [c["name"] for c in found] == ["TestRail"]
    assert found[0]["source_url"] == "https://example.com/list"


def test_profile_drops_wrong_company_and_revenue_estimate_sites(monkeypatch):
    right = "Xray, the test management app for Jira, raised $10 million in a funding round in 2024."
    retail = "Xray retail stores sell clothing; Xray was valued at $300 million in 2023."
    estimate = "Xray test management revenue estimate: Xray raised $99 million (estimate)."
    pages = [_ev("https://news.example.com/xray", right), _ev("https://shop.example.com/xray", retail),
             _ev("https://prospeo.io/c/xray", estimate)]

    async def fake_gather(*a, **k):
        return pages

    monkeypatch.setattr(modules, "gather", fake_gather)
    # After the wrong-company page is filtered out, sources are [news, prospeo].
    reply = {"facts": [
        {"field": "total_funding", "value": "$10M", "date": "2024", "source": 1, "quote": "raised $10 million in a funding round"},
        {"field": "total_funding", "value": "$99M", "source": 2, "quote": "Xray raised $99 million"},
    ]}
    router = _router(monkeypatch, [reply])
    comp = {"name": "Xray", "kind": "direct", "source_url": "", "quote": ""}
    out = asyncio.run(modules.profile_competitors(router, Brief(industry="Test management platforms"), [comp],
                                                  TIERS["quick"], _no_progress))
    assert [(f.type, f.claim) for f in out] == [("total_funding", "Xray total funding: $10M")]


def test_matrix_handles_open_source_and_parent_companies():
    findings = [
        {"ref": "F1", "module": "competitors", "entity": "TestRail", "type": "valuation", "claim": "TestRail valuation: $1B", "date_of_fact": "2025"},
        {"ref": "F2", "module": "competitors", "entity": "Zephyr", "type": "star_product", "claim": "Zephyr star product: Zephyr Scale", "date_of_fact": ""},
    ]
    candidates = [
        {"name": "TestRail", "kind": "direct"},
        {"name": "Zephyr", "kind": "direct", "parent_company": "SmartBear"},
        {"name": "TestLink", "kind": "indirect", "open_source": True},
    ]
    rows = {r["competitor"]: r for r in modules.competitor_matrix(findings, candidates, ["TestRail", "Zephyr", "TestLink"])}
    assert rows["TestRail"]["valuation"] == "$1B (2025)" and rows["TestRail"]["citations"] == ["F1"]
    assert rows["Zephyr"]["valuation"] == "Part of SmartBear"
    assert rows["Zephyr"]["star_product"] == "Zephyr Scale"
    assert rows["TestLink"]["valuation"] == "Open source (no valuation)"


def test_report_adds_caution_when_fallback_findings_are_used(monkeypatch):
    findings = [
        {"ref": f"F{i}", "module": "market_research", "type": "market_size", "claim": f"c{i}", "confidence": "high",
         "date_of_fact": "", "fallback_model": i == 1}
        for i in range(1, 4)
    ]
    router = _router(monkeypatch, [{"x": 1}, {"summary_md": "- point [F1]", "open_questions": ["q"]}])
    out = asyncio.run(modules.write_report(router, Brief(industry="Voice AI", modules=["market_research"]), findings, [], []))
    assert out["market_research_md"].startswith(modules.CAUTION)
    assert out["executive_summary_md"].startswith(modules.CAUTION)
    assert out["open_questions"] == ["q"]


def test_funding_needs_this_company_not_a_longer_name():
    from app.engine.modules import _trusted_for

    db = "https://www.cbinsights.com/company/micro-xray-tech/financials"
    assert not _trusted_for("last_round", db, "Xray", "Seed - II", "Xray's latest round was a Seed")
    assert not _trusted_for("last_round", "https://news.example/a", "Xray", "Seed - II",
                            "Micro Xray Tech's latest funding round was a Seed - II")
    assert not _trusted_for("total_funding", "https://news.example/a", "Retell AI", "0", "Retell AI raised 0")
    assert _trusted_for("valuation", "https://www.cbinsights.com/company/qase", "Qase", "$10M", "Qase raised $10M")
    assert _trusted_for("valuation", "https://news.example/a", "Sierra", "$30 billion", "Sierra AI is valued at $30 billion")
