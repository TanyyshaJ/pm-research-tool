"""Phase 2-4: all agents, tables built from findings, uploads, Fit Check privacy, exports."""

from __future__ import annotations

import asyncio
import io
import json

import httpx
import pytest

from app.engine import agents
from app.engine.evidence import Evidence
from app.engine.modules import clean_star_product
from app.engine.planner import build_plan
from app.engine.providers import Limits, Provider
from app.engine.router import QuotaExhausted, Router
from app.pipeline import execute_run
from app.schemas import Brief
from app.tiers import TIERS
from tests.conftest import signup

ALL = ["market_research", "competitors", "features", "customers", "pricing", "news", "opportunities"]


async def _no_sleep(_: float) -> None:
    return None


async def _no_progress(*a, **k) -> None:
    return None


def _router(monkeypatch, replies, providers=None, seen=None) -> Router:
    monkeypatch.setenv("T_KEY", "x")
    queue = list(replies)

    def handler(req: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(json.loads(req.content))
        body = queue.pop(0) if queue else {}
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(body)}}],
                                         "usage": {"prompt_tokens": 500, "completion_tokens": 100}})

    p = providers or [Provider("groq", "https://groq.test/v1", "T_KEY", {"strong": "big", "fast": "small"},
                               Limits(1000, 10_000_000, 10_000, 100_000_000))]
    return Router(providers=p, transport=httpx.MockTransport(handler), sleep=_no_sleep)


def _f(ref, module, type_, claim, entity="", conf="medium", date=""):
    return {"ref": ref, "id": ref.lower(), "module": module, "type": type_, "claim": claim, "entity": entity,
            "confidence": conf, "date_of_fact": date, "sources": [{"url": "https://x.test", "quote": "q"}],
            "fallback_model": False}


# ---- planner ---------------------------------------------------------------------------
def test_planner_adds_prerequisites_and_skips_fit_check_without_a_product():
    plan = build_plan(Brief(industry="Voice AI", modules=["features", "fit_check"]), True)
    assert "competitors" in plan.modules and "fit_check" not in plan.modules
    assert any("Fit Check skipped" in a for a in plan.added)
    with_product = build_plan(Brief(industry="Voice AI", modules=["features", "fit_check"], product_name="Acme"), True)
    assert "fit_check" in with_product.modules
    full = build_plan(Brief(industry="Voice AI", modules=ALL), True)
    small = build_plan(Brief(industry="Voice AI", modules=["market_research"]), True)
    assert small.estimate_tokens < full.estimate_tokens <= full.token_budget


# ---- star product cells --------------------------------------------------------------
@pytest.mark.parametrize("value,expected", [
    ("Enterprise conversational AI platform", ""),
    ("Voice AI agents for customer service", ""),
    ("Ghostwriter (2026-11-24)", "Ghostwriter"),
    ("Fin Voice", "Fin Voice"),
    ("TestRail", "TestRail"),
    ("AI Voice Agents and case orchestration", ""),
])
def test_star_product_rejects_dates_and_generic_phrases(value, expected):
    assert clean_star_product(value, "Acme", "Voice AI agents for customer service") == expected


# ---- deep dive (features + pricing) ------------------------------------------------------
def test_deep_dive_keeps_only_quoted_facts_about_the_company(monkeypatch):
    page = ("Qase pricing: Startup plan is $24 per user per month. Qase offers AI test case generation "
            "and a Jira integration for every team. A free plan covers up to 3 users.")
    reply = {"facts": [
        {"field": "feature", "value": "AI Test Case Generation", "tag": "new", "source": 1, "quote": "Qase offers AI test case generation"},
        {"field": "feature", "value": "Jira Integration", "source": 1, "quote": "a Jira integration for every team"},
        {"field": "feature", "value": "Made Up", "source": 1, "quote": "this quote is not on the page"},
        {"field": "price_point", "value": "Startup: $24 per user per month", "source": 1, "quote": "Startup plan is $24 per user per month"},
        {"field": "free_tier", "value": "Free plan up to 3 users", "source": 1, "quote": "A free plan covers up to 3 users"},
    ]}

    async def fake_gather(*a, **k):
        return [Evidence("https://qase.io/pricing", "Pricing", "", [page], page)]

    monkeypatch.setattr(agents, "gather", fake_gather)
    out = asyncio.run(agents.deep_dive(_router(monkeypatch, [reply]), Brief(industry="Test management"),
                                       [({"name": "Qase", "website": "https://qase.io"}, {"features", "pricing"})],
                                       TIERS["quick"], _no_progress))
    feats = {f.claim: f for f in out["features"]}
    assert set(feats) == {"Qase: AI Test Case Generation", "Qase: Jira Integration"}
    assert feats["Qase: AI Test Case Generation"].type == "feature_new"
    assert {f.type for f in out["pricing"]} == {"price_point", "free_tier"}


def test_feature_matrix_tags_table_stakes_differentiators_and_emerging():
    fs = []
    i = 0
    for comp in ["A", "B", "C", "D"]:
        for feat in ["Call Recording", "Analytics"]:
            i += 1
            fs.append(_f(f"F{i}", "features", "feature", f"{comp}: {feat}", comp))
    fs.append(_f("F20", "features", "feature", "A: Voice Cloning", "A"))
    fs.append(_f("F21", "features", "feature_new", "B: Agent Copilot", "B"))
    fs.append(_f("F22", "features", "feature", "C: call recordings", "C"))  # same feature, other wording
    m = agents.feature_matrix(fs)
    tags = {r["feature"]: r["tag"] for r in m["rows"]}
    assert tags["Call Recording"] == "table stakes" and tags["Analytics"] == "table stakes"
    assert tags["Voice Cloning"] == "differentiator" and tags["Agent Copilot"] == "emerging"
    assert len(m["rows"]) == 4 and m["competitors"] == ["A", "B", "C", "D"]


def test_pricing_table_and_timeline_are_built_from_findings():
    fs = [
        _f("F1", "pricing", "pricing_model", "Acme pricing model: per seat", "Acme"),
        _f("F2", "pricing", "price_point", "Acme price: Pro: $29 per user per month", "Acme"),
        _f("F3", "news", "funding", "Acme raised $20M", "Acme", date="March 2026"),
        _f("F4", "news", "launch", "Beta launched X", "Beta", date="2026-09-01"),
        _f("F5", "news", "acquisition", "Gamma bought Delta", "Gamma", date=""),
    ]
    table = agents.pricing_table(fs, ["Acme"])
    assert table[0]["model"] == "per seat" and table[0]["plans"] == ["Pro: $29 per user per month"]
    assert [r["ref"] for r in agents.timeline(fs)] == ["F4", "F3", "F5"]


# ---- opportunities ----------------------------------------------------------------------
def test_opportunities_need_two_real_citations_and_are_scored(monkeypatch):
    fs = [_f("F1", "customers", "pain", "Setup is slow", conf="high"), _f("F2", "features", "feature", "A: X", "A"),
          _f("F3", "market_research", "trend", "SMBs adopt fast", conf="high")]
    reply = {"opportunities": [
        {"title": "Fast setup for SMBs", "type": "underserved_segment", "description": "d", "why_now": "w",
         "evidence": ["F1", "F3", "F99"], "risks": "r"},
        {"title": "One weak idea", "evidence": ["F2"]},
        {"title": "Invented", "evidence": ["F98", "F99"]},
    ]}
    out = asyncio.run(agents.opportunities(_router(monkeypatch, [reply]), Brief(industry="Voice AI"), fs, []))
    assert [o["title"] for o in out["items"]] == ["Fast setup for SMBs"]
    assert out["items"][0]["evidence"] == ["F1", "F3"] and out["items"][0]["strength"] in ("moderate", "strong")
    assert "[F1][F3]" in agents.opportunities_md(out)


def test_uploaded_documents_never_go_to_the_gemini_fallback(monkeypatch):
    monkeypatch.setenv("G_KEY", "x")
    gemini = Provider("gemini", "https://gemini.test", "G_KEY", {"strong": "flash", "fast": "lite"},
                      Limits(1000, 10_000_000, 10_000, 100_000_000), fallback=True, public_data_only=True)
    router = _router(monkeypatch, [], providers=[gemini])
    fs = [_f("F1", "customers", "pain", "Setup is slow")]
    docs = [("strategy.md", "Our strategy: win SMB contact centers with fast setup and voice agents. " * 5)]
    with pytest.raises(QuotaExhausted):
        asyncio.run(agents.opportunities(router, Brief(industry="Voice AI"), fs, docs))
    # Without documents the same call may use the fallback.
    asyncio.run(agents.opportunities(_router(monkeypatch, [{"opportunities": []}], providers=[gemini]), Brief(industry="Voice AI"), fs, []))


def test_fit_check_renders_doc_citations_as_file_names(monkeypatch):
    reply = {"position_md": "You lead on setup speed [D1] and trail on analytics [F1].",
             "strengths": [{"point": "Fast setup", "refs": ["D1"]}],
             "gaps": [{"feature": "Analytics", "who_has": ["A"], "refs": ["F1"]}],
             "positioning_md": "Own SMB.", "questions": ["Will SMBs pay?"]}
    fs = [_f("F1", "features", "feature", "A: Analytics", "A")]
    docs = [("prd.md", "Acme voice agent PRD: setup in five minutes, features, customers, pricing per minute.")]
    seen: list = []
    data = asyncio.run(agents.fit_check(_router(monkeypatch, [reply], seen=seen),
                                        Brief(industry="Voice AI", product_name="Acme"), fs, docs, None))
    md = agents.fit_check_md(data)
    assert "_(source: prd.md)_" in md and "[F1]" in md and "| Analytics | A | [F1] |" in md
    assert "five minutes" in seen[0]["messages"][1]["content"]  # the passage reached the model


# ---- end to end on the demo engine -----------------------------------------------------
def _docx_bytes(text: str) -> bytes:
    import docx

    d = docx.Document()
    d.add_paragraph(text)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def test_uploads_are_private_to_their_workspace(client):
    a = signup(client, "a@example.com")
    b = signup(client, "b@example.com")
    r = client.post("/api/documents", files={"file": ("prd.docx", _docx_bytes("Our product PRD: voice agents for clinics."), "application/octet-stream")}, headers=a)
    assert r.status_code == 201, r.text
    doc = r.json()
    assert doc["kind"] == "docx" and doc["chars"] > 10
    assert client.post("/api/documents", files={"file": ("x.exe", b"MZ", "application/octet-stream")}, headers=a).status_code == 400
    assert [d["id"] for d in client.get("/api/documents", headers=a).json()] == [doc["id"]]
    assert client.get("/api/documents", headers=b).json() == []
    brief = {"industry": "Voice AI", "depth": "quick", "modules": ["market_research", "fit_check"], "document_ids": [doc["id"]]}
    assert client.post("/api/runs", json={"brief": brief, "checkpoint": False}, headers=b).status_code == 404
    assert client.delete(f"/api/documents/{doc['id']}", headers=b).status_code == 404
    assert client.delete(f"/api/documents/{doc['id']}", headers=a).status_code == 204


def test_full_run_fills_every_tab_and_exports_markdown(client, fresh_db):
    headers = signup(client)
    doc = client.post("/api/documents", files={"file": ("notes.md", b"# Acme\nWe sell voice agents to dental clinics.", "text/markdown")},
                      headers=headers).json()
    brief = {"industry": "Voice AI", "depth": "quick", "modules": ALL + ["fit_check"], "product_name": "Acme",
             "document_ids": [doc["id"]]}
    run = client.post("/api/runs", json={"brief": brief, "checkpoint": False}, headers=headers).json()
    assert run["brief"]["modules"] == ALL[:6] + ["opportunities", "fit_check"]
    asyncio.run(execute_run(run["id"]))
    rep = client.get(f"/api/runs/{run['id']}/report", headers=headers).json()
    assert rep["run"]["status"] == "done", rep["run"]["error"]
    mods = {r["module"]: r for r in rep["reports"]}
    assert set(mods) == {"summary", *ALL, "fit_check"}
    assert mods["features"]["data"]["matrix"]["rows"]
    assert mods["pricing"]["data"]["table"] and mods["news"]["data"]["timeline"] and mods["customers"]["data"]["voices"]
    assert mods["opportunities"]["data"]["items"][0]["doc_refs"] == 1
    assert "notes.md" in mods["fit_check"]["markdown"]
    assert {f["module"] for f in rep["findings"]} >= {"market_research", "competitors", "features", "customers", "pricing", "news"}
    md = client.get(f"/api/runs/{run['id']}/export.md", headers=headers)
    assert md.status_code == 200 and "attachment" in md.headers["content-disposition"]
    text = md.text
    for heading in ("## Feature landscape", "## Pricing and business models", "## Trends and moves", "## Sources", "| Feature | Tag |"):
        assert heading in text
    # Deep dives are cached across workspaces like profiles.
    other = signup(client, "b@example.com")
    run2 = client.post("/api/runs", json={"brief": {**brief, "document_ids": [], "product_name": ""}, "checkpoint": False}, headers=other).json()
    calls_before = len([c for c in fresh_db.calls if c.startswith("deep_dive:")])
    asyncio.run(execute_run(run2["id"]))
    assert len([c for c in fresh_db.calls if c.startswith("deep_dive:")]) == calls_before


def test_date_key_orders_loose_dates():
    assert agents.date_key("2026-03-04") > agents.date_key("March 2026") > agents.date_key("February 2026") > agents.date_key("Q4 2025") > agents.date_key("2025")
    assert agents.date_key("sometime") == (0, 0, 0)
