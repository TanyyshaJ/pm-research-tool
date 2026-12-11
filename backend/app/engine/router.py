"""One entry point for every model call: picks a free provider with room and records usage.

Order of preference is the provider list order (Groq first). For each call the router picks the
provider that can serve it soonest, waits if needed, and on a 429 or 5xx marks that provider
busy and moves on. It never retries in a tight loop. If no provider can take a call today it
raises ``QuotaExhausted`` so the pipeline can pause the run and resume later.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import sys
import time
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any

import httpx

from app.engine.limiter import Limiter
from app.engine.providers import Provider, default_providers

MAX_WAIT_S = 90.0  # longer than this and we'd rather try the next provider
MAX_ROUNDS = 4  # times we wait out a moment when every provider is rate limiting us


class QuotaExhausted(Exception):
    """Every provider is out of free quota for now."""


class NoProviders(Exception):
    """No provider has an API key set."""


class BudgetExhausted(Exception):
    """The run used its token budget (research stops at 90%; the report may use the rest)."""


class RunCancelled(BudgetExhausted):
    """The user cancelled the run: agents stop the same way they do at the budget."""


@dataclass
class Completion:
    text: str
    provider: str
    model: str
    input_tokens: int
    output_tokens: int
    fallback: bool  # written by a closed-weight fallback model: show a caution label
    seconds: float

    def json(self) -> Any:
        return parse_json(self.text)


@dataclass
class Usage:
    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    rate_limited: int = 0
    waited_s: float = 0.0
    seconds: float = 0.0


def estimate_tokens(text: str) -> int:
    return max(1, len(text) // 4)


def parse_json(text: str) -> Any:
    """Models wrap JSON in prose or fences now and then; take the outermost object or array."""
    text = text.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if fence:
        text = fence.group(1).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    for open_c, close_c in (("{", "}"), ("[", "]")):
        start, end = text.find(open_c), text.rfind(close_c)
        if start != -1 and end > start:
            try:
                return json.loads(text[start : end + 1])
            except json.JSONDecodeError:
                continue
    raise ValueError(f"model did not return JSON: {text[:200]!r}")


@dataclass
class Router:
    providers: list[Provider] = field(default_factory=default_providers)
    transport: httpx.AsyncBaseTransport | None = None  # tests inject a mock
    sleep: Any = asyncio.sleep
    usage: dict[tuple[str, str], Usage] = field(default_factory=lambda: defaultdict(Usage))
    # Run-level controls, all optional: a token ceiling, a cancel check and a usage sink that
    # persists each call (agent, provider:model, Completion).
    token_budget: int | None = None
    stop_research_at: float = 0.9
    should_stop: Any = None
    on_usage: Any = None
    _limiters: dict[str, Limiter] = field(default_factory=dict)
    _client: httpx.AsyncClient | None = None

    def __post_init__(self) -> None:
        self.providers = [p for p in self.providers if p.api_key]
        if not self.providers:
            raise NoProviders(
                "Set at least one of GROQ_API_KEY, GEMINI_API_KEY, OPENROUTER_API_KEY, "
                "CLOUDFLARE_API_TOKEN (all have free tiers)."
            )
        # Groq and others meter each model separately, so limits are kept per provider and model.
        for p in self.providers:
            for role in ("strong", "fast"):
                for model in p.models_for(role):
                    self._limiter(p, model)

    def _limiter(self, p: Provider, model: str) -> Limiter:
        key = f"{p.name}:{model}"
        if key not in self._limiters:
            self._limiters[key] = Limiter(p.limits)
        return self._limiters[key]

    @property
    def client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=120, transport=self.transport)
        return self._client

    async def aclose(self) -> None:
        if self._client is not None:
            await self._client.aclose()

    def _candidates(self, role: str, tokens: int, private: bool) -> list[tuple[float, int, Provider, str]]:
        out = []
        for i, p in enumerate(self.providers):
            if private and p.public_data_only:
                continue
            for model in p.models_for(role):
                wait = self._limiter(p, model).wait_time(tokens)
                if wait is not None:
                    out.append((wait, i, p, model))
        # Open-weight providers first, even at the cost of a short wait; the closed-weight
        # fallback only when every open provider would keep us waiting over 30 seconds.
        return sorted(out, key=lambda t: (t[0] > 30, t[2].fallback, t[0] > 5, t[1], t[0]))

    @property
    def tokens_used(self) -> int:
        return sum(u.input_tokens + u.output_tokens for u in self.usage.values())

    @property
    def research_should_stop(self) -> bool:
        return self.token_budget is not None and self.tokens_used >= self.token_budget * self.stop_research_at

    def _check_budget(self, agent: str, synthesis: bool) -> None:
        if self.should_stop is not None and self.should_stop():
            raise RunCancelled(f"{agent}: run cancelled")
        if self.token_budget is None:
            return
        if self.tokens_used >= self.token_budget or (not synthesis and self.research_should_stop):
            raise BudgetExhausted(f"{agent}: run token budget reached")

    async def complete(
        self,
        *,
        agent: str,
        system: str,
        user: str,
        role: str = "strong",
        max_tokens: int = 2_000,
        json_mode: bool = False,
        private: bool = False,
        temperature: float = 0.2,
        synthesis: bool = False,
    ) -> Completion:
        self._check_budget(agent, synthesis)
        est = estimate_tokens(system) + estimate_tokens(user) + max_tokens
        tried: set[str] = set()
        rounds = 0
        while True:
            cands = [c for c in self._candidates(role, est, private) if f"{c[2].name}:{c[3]}" not in tried]
            if not cands and tried and rounds < MAX_ROUNDS:
                # Every provider said "slow down": wait for the soonest one to reopen, then retry all.
                rounds += 1
                tried.clear()
                soonest = min(
                    (lim.blocked_until - lim.clock() for lim in self._limiters.values()),
                    default=0.0,
                )
                pause = min(max(soonest, 5.0), MAX_WAIT_S)
                self.usage[(agent, "waiting")].waited_s += pause
                await self.sleep(pause)
                continue
            if not cands:
                raise QuotaExhausted(f"{agent}: no free provider has room (tried {sorted(tried)})")
            wait, _, provider, model = cands[0]
            if wait > MAX_WAIT_S and len(cands) > 1:
                wait, _, provider, model = min(cands, key=lambda c: c[0])
            lane = f"{provider.name}:{model}"
            if wait > 0:
                # Sleep, then re-check: other agents may have taken the room while we waited.
                self.usage[(agent, lane)].waited_s += wait
                await self.sleep(wait)
                continue
            limiter = self._limiter(provider, model)
            entry = limiter.reserve(est)
            try:
                result = await self._call(provider, model, system, user, max_tokens, json_mode, temperature)
            except _RateLimited as e:
                limiter.settle(entry, 0)
                limiter.block_for(e.retry_after)
                self.usage[(agent, lane)].rate_limited += 1
                tried.add(lane)
                continue
            except _ProviderError:
                limiter.settle(entry, 0)
                limiter.block_for(30)
                tried.add(lane)
                continue
            limiter.settle(entry, result.input_tokens + result.output_tokens)
            u = self.usage[(agent, lane)]
            u.calls += 1
            u.input_tokens += result.input_tokens
            u.output_tokens += result.output_tokens
            u.seconds += result.seconds
            if self.on_usage is not None:
                self.on_usage(agent, lane, result)
            return result

    async def _call(
        self, p: Provider, model: str, system: str, user: str, max_tokens: int, json_mode: bool, temperature: float
    ) -> Completion:
        body: dict[str, Any] = {
            "model": model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "max_tokens": max_tokens,
            "temperature": temperature,
        }
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        for prefix, extra in p.extra_body.items():
            if model.startswith(prefix):
                body.update(extra)
        headers = {"Authorization": f"Bearer {p.api_key}", **p.extra_headers}
        started = time.monotonic()
        try:
            r = await self.client.post(f"{p.base_url}/chat/completions", json=body, headers=headers)
        except httpx.HTTPError as e:
            raise _ProviderError(str(e)) from e
        if r.status_code == 429:
            if os.environ.get("PMR_DEBUG"):
                print(f"[429] {p.name} {model}: {r.text[:160]}", file=sys.stderr)
            raise _RateLimited(_retry_after(r))
        if r.status_code >= 500 or r.status_code in (401, 403, 404):
            raise _ProviderError(f"{p.name} {r.status_code}: {r.text[:200]}")
        if r.status_code >= 400:
            # A 400 is usually our request (e.g. json mode unsupported): retry once without it.
            if json_mode:
                return await self._call(p, model, system, user, max_tokens, False, temperature)
            raise _ProviderError(f"{p.name} {r.status_code}: {r.text[:200]}")
        data = r.json()
        usage = data.get("usage") or {}
        text = (data["choices"][0]["message"].get("content") or "").strip()
        return Completion(
            text=text,
            provider=p.name,
            model=model or "",
            input_tokens=int(usage.get("prompt_tokens") or estimate_tokens(system + user)),
            output_tokens=int(usage.get("completion_tokens") or estimate_tokens(text)),
            fallback=p.fallback,
            seconds=time.monotonic() - started,
        )

    def report(self) -> list[dict[str, Any]]:
        rows = []
        for (agent, provider), u in sorted(self.usage.items()):
            rows.append({"agent": agent, "provider": provider, **u.__dict__})
        return rows


class _RateLimited(Exception):
    def __init__(self, retry_after: float):
        self.retry_after = retry_after


class _ProviderError(Exception):
    pass


def _retry_after(r: httpx.Response) -> float:
    for h in ("retry-after", "x-ratelimit-reset-tokens", "x-ratelimit-reset-requests"):
        v = r.headers.get(h)
        if not v:
            continue
        m = re.match(r"^\s*([\d.]+)\s*(ms|s|m)?", v)
        if m:
            n = float(m.group(1))
            unit = m.group(2) or "s"
            return n / 1000 if unit == "ms" else n * 60 if unit == "m" else n
    return 20.0
