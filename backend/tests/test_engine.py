"""Free engine: limiter, router fallbacks and caution flag, ranker, quote verification."""

from __future__ import annotations

import asyncio
import json

import httpx
import pytest

from app.engine import evidence as ev_mod
from app.engine.limiter import Limiter
from app.engine.providers import Limits, Provider
from app.engine.ranker import top_passages
from app.engine.router import NoProviders, QuotaExhausted, Router, parse_json


class Clock:
    def __init__(self) -> None:
        self.t = 1000.0

    def __call__(self) -> float:
        return self.t


def test_limiter_waits_for_token_window_and_refuses_past_daily_cap():
    clock = Clock()
    lim = Limiter(Limits(rpm=30, tpm=8_000, rpd=3, tpd=100_000), clock=clock)
    assert lim.wait_time(5_000) == 0
    lim.reserve(5_000)
    clock.t += 10
    assert lim.wait_time(5_000) == pytest.approx(50)  # first entry ages out at t+60
    clock.t += 50
    assert lim.wait_time(5_000) == 0
    lim.reserve(1)
    lim.reserve(1)
    assert lim.wait_time(1) is None  # rpd=3 used up


def _provider(name: str, key_env: str, **kw) -> Provider:
    return Provider(name, f"https://{name}.test/v1", key_env, {"strong": f"{name}-big", "fast": f"{name}-small"},
                    Limits(30, 100_000, 1_000, 1_000_000), **kw)


def _ok(text: str) -> httpx.Response:
    return httpx.Response(200, json={"choices": [{"message": {"content": text}}],
                                     "usage": {"prompt_tokens": 100, "completion_tokens": 20}})


async def _no_sleep(_: float) -> None:
    return None


def test_router_falls_back_on_429_and_marks_fallback(monkeypatch):
    monkeypatch.setenv("A_KEY", "x")
    monkeypatch.setenv("B_KEY", "y")
    calls = []

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append(req.url.host)
        if req.url.host == "groq.test":
            return httpx.Response(429, headers={"retry-after": "12"})
        return _ok('{"ok": true}')

    router = Router(
        providers=[_provider("groq", "A_KEY"), _provider("gemini", "B_KEY", fallback=True, public_data_only=True)],
        transport=httpx.MockTransport(handler),
        sleep=_no_sleep,
    )
    comp = asyncio.run(router.complete(agent="t", system="s", user="u", json_mode=True))
    assert calls == ["groq.test", "gemini.test"]
    assert comp.provider == "gemini" and comp.fallback and comp.json() == {"ok": True}
    rows = {r["provider"]: r for r in router.report()}
    assert rows["groq:groq-big"]["rate_limited"] == 1 and rows["gemini:gemini-big"]["calls"] == 1


def test_private_data_never_goes_to_public_only_provider(monkeypatch):
    monkeypatch.setenv("B_KEY", "y")
    router = Router(providers=[_provider("gemini", "B_KEY", public_data_only=True)],
                    transport=httpx.MockTransport(lambda r: _ok("x")), sleep=_no_sleep)
    with pytest.raises(QuotaExhausted):
        asyncio.run(router.complete(agent="t", system="s", user="uploaded doc", private=True))


def test_router_needs_a_key(monkeypatch):
    monkeypatch.delenv("A_KEY", raising=False)
    with pytest.raises(NoProviders):
        Router(providers=[_provider("groq", "A_KEY")])


def test_parse_json_handles_fences_and_prose():
    assert parse_json('Here you go:\n```json\n{"a": 1}\n```') == {"a": 1}
    assert parse_json('Sure! {"a": [1, 2]} hope it helps') == {"a": [1, 2]}


def test_ranker_prefers_passages_that_answer_the_question():
    text = "\n".join(
        ["Our team loves coffee and long walks on the beach. " * 10,
         "The voice AI market was valued at $2.3 billion in 2025 and will grow at a 34% CAGR. " * 3,
         "Contact us for a demo. " * 20]
    )
    top = top_passages(text, "voice AI market size CAGR", k=1)
    assert len(top) == 1 and "$2.3 billion" in top[0]


def test_extract_drops_findings_whose_quote_is_not_on_the_page(monkeypatch):
    monkeypatch.setenv("A_KEY", "x")
    payload = {"findings": [
        {"claim": "Market is $2.3B", "source": 1, "quote": "valued at $2.3 billion in 2025", "kind": "market_size"},
        {"claim": "Market is $9B", "source": 1, "quote": "valued at $9 billion", "kind": "market_size"},
    ]}
    router = Router(providers=[_provider("groq", "A_KEY")],
                    transport=httpx.MockTransport(lambda r: _ok(json.dumps(payload))), sleep=_no_sleep)
    page = "Analysts say the market was valued at $2.3 billion in 2025, growing fast."
    evidence = [ev_mod.Evidence("https://example.com/r", "Report", "2025", [page], page)]
    found = asyncio.run(ev_mod.extract(router, agent="market", question="size", kinds="market_size", evidence=evidence))
    assert [f.claim for f in found] == ["Market is $2.3B"]
    assert found[0].fallback_model is False


def test_reader_extracts_article_text_without_a_model():
    from app.engine.reader import extract

    paras = "".join(
        f"<p>Paragraph {i}: the voice AI market was valued at ${i}.5 billion in 202{i} per firm {i}.</p>"
        for i in range(5)
    )
    html = f"<html><head><title>Report</title></head><body><nav>menu</nav><article>{paras}</article></body></html>"
    page = extract("https://example.com", html)
    assert page is not None and "$3.5 billion" in page.text and "menu" not in page.text
