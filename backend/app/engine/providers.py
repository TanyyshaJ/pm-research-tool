"""Free LLM providers and their published free-tier limits.

All four speak the OpenAI chat-completions format, so one small client covers them. Limits are
the free-tier numbers as of December 2026; they change often, so each can be overridden with an
environment variable (e.g. ``GROQ_TPM=6000``). Re-check the provider consoles before tuning.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Limits:
    rpm: int  # requests per minute
    tpm: int  # tokens per minute (input + output)
    rpd: int  # requests per day
    tpd: int  # tokens per day


@dataclass(frozen=True)
class Provider:
    name: str
    base_url: str
    key_env: str
    models: dict[str, str]  # role -> provider model id
    limits: Limits
    # Closed-weight fallback: findings it writes carry a caution label in the report.
    fallback: bool = False
    # Never send uploaded documents here (free-tier data may be used for training).
    public_data_only: bool = False
    extra_headers: dict[str, str] = field(default_factory=dict)

    @property
    def api_key(self) -> str | None:
        return os.environ.get(self.key_env) or None

    def model_for(self, role: str) -> str | None:
        return self.models.get(role) or self.models.get("default")


def _limits(prefix: str, rpm: int, tpm: int, rpd: int, tpd: int) -> Limits:
    def env(name: str, default: int) -> int:
        return int(os.environ.get(f"{prefix}_{name}", default))

    return Limits(env("RPM", rpm), env("TPM", tpm), env("RPD", rpd), env("TPD", tpd))


# Roles: "strong" plans and writes tabs; "fast" extracts facts from page passages.
def default_providers() -> list[Provider]:
    """Providers in fallback order. Those without a key in the environment are skipped."""
    cf_account = os.environ.get("CLOUDFLARE_ACCOUNT_ID", "")
    return [
        Provider(
            name="groq",
            base_url="https://api.groq.com/openai/v1",
            key_env="GROQ_API_KEY",
            models={"strong": "openai/gpt-oss-120b", "fast": "openai/gpt-oss-20b"},
            limits=_limits("GROQ", rpm=30, tpm=8_000, rpd=1_000, tpd=200_000),
        ),
        Provider(
            name="gemini",
            base_url="https://generativelanguage.googleapis.com/v1beta/openai",
            key_env="GEMINI_API_KEY",
            models={"strong": "gemini-3.8-flash", "fast": "gemini-flash-lite-latest"},
            # Google shows free limits only in the AI Studio console; conservative defaults.
            limits=_limits("GEMINI", rpm=10, tpm=250_000, rpd=250, tpd=2_000_000),
            fallback=True,
            public_data_only=True,
        ),
        Provider(
            name="openrouter",
            base_url="https://openrouter.ai/api/v1",
            key_env="OPENROUTER_API_KEY",
            # gpt-oss left the :free list in Dec 2026; check openrouter.ai/models?q=:free
            models={"strong": "nvidia/nemotron-3-ultra-550b-a55b:free", "fast": "google/gemma-4-31b-it:free"},
            limits=_limits("OPENROUTER", rpm=20, tpm=100_000, rpd=50, tpd=2_000_000),
        ),
        Provider(
            name="cloudflare",
            base_url=f"https://api.cloudflare.com/client/v4/accounts/{cf_account}/ai/v1",
            key_env="CLOUDFLARE_API_TOKEN",
            models={"default": "@cf/openai/gpt-oss-120b"},
            limits=_limits("CLOUDFLARE", rpm=300, tpm=60_000, rpd=2_000, tpd=300_000),
        ),
    ]
