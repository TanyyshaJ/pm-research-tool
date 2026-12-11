"""Shared contracts: the Research Brief every agent reads, findings, plans and API bodies."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Module = Literal["market_research", "competitors"]
MVP_MODULES: tuple[str, ...] = ("market_research", "competitors")
Depth = Literal["quick", "standard", "deep"]


class Customer(BaseModel):
    size: list[str] = Field(default_factory=list)  # smb | mid-market | enterprise
    model: str = "B2B"


class Brief(BaseModel):
    """The one contract between intake and every agent (architecture doc)."""

    industry: str = Field(min_length=2, max_length=120)
    segment: str = ""
    angle: str = "building_product"
    customer: Customer = Field(default_factory=Customer)
    region: str = "Global"
    horizon_months: int = 24
    depth: Depth = "standard"
    modules: list[Module] = Field(default_factory=lambda: list(MVP_MODULES))
    known_competitors: list[str] = Field(default_factory=list)
    notes: str = ""

    def as_prompt(self) -> str:
        sizes = ", ".join(self.customer.size) or "any size"
        lines = [
            f"Industry: {self.industry}",
            f"Segment focus: {self.segment or 'whole industry'}",
            f"User's angle: {self.angle.replace('_', ' ')}",
            f"Customers: {sizes}, {self.customer.model}",
            f"Region: {self.region}",
            f"Time horizon: {self.horizon_months} months",
        ]
        if self.known_competitors:
            lines.append("Competitors the user already knows: " + ", ".join(self.known_competitors))
        if self.notes:
            lines.append(f"User notes: {self.notes}")
        return "\n".join(lines)


class Source(BaseModel):
    url: str
    title: str = ""
    fetched_at: str = ""
    quote: str = ""


class FindingIn(BaseModel):
    """What a research sub-agent submits. Every claim must carry a source."""

    claim: str
    type: str  # market_size | trend | funding | launch | pricing | positioning | regulation | ...
    entity: str = ""
    sources: list[Source] = Field(min_length=1)
    date_of_fact: str = ""
    confidence: Literal["high", "medium", "low"] = "medium"
    fallback_model: bool = False  # written by a closed-weight fallback model: show a caution label


class PlanTask(BaseModel):
    id: str
    module: str
    kind: str  # scout | research_angle | competitor_discovery | competitor_profile | synthesis
    label: str


class Plan(BaseModel):
    modules: list[str]
    added: list[str] = Field(default_factory=list)  # prerequisites the planner added, with why
    tasks: list[PlanTask]
    estimate_tokens: int
    token_budget: int
    minutes: str
    checkpoint: bool


# ---- API bodies -----------------------------------------------------------------------
class SignupIn(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=8, max_length=200)
    name: str = ""
    workspace_name: str = ""


class LoginIn(BaseModel):
    email: str
    password: str


class TokenOut(BaseModel):
    token: str
    user_id: str
    workspace_id: str


class ScoutIn(BaseModel):
    industry: str = Field(min_length=2, max_length=120)


class PlanIn(BaseModel):
    brief: Brief
    checkpoint: bool = True


class ApproveIn(BaseModel):
    competitors: list[str] = Field(min_length=1, max_length=40)
