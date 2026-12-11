"""Build the hand-run reports (docs/reports/*.json) from the finding lists in this folder.

    python docs/reports/src/build.py

Refs are F1..Fn in list order: market findings first, then competitor findings. The Markdown
below cites those refs, so append new findings at the end of a list rather than inserting.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))

import market_testmgmt  # noqa: E402
import market_voice  # noqa: E402


def load(market: list[dict], comp_file: str) -> list[dict]:
    comps = json.loads((HERE / comp_file).read_text())
    for f in comps:
        f["module"] = "competitors"
        f["agent"] = "hand-run"
        for s in f["sources"]:
            s.setdefault("fetched_at", "2026-11-30")
    out = []
    for i, f in enumerate(market + comps, 1):
        out.append({"ref": f"F{i}", "agent": "hand-run", **f})
    return out


def row(competitor, kind, positioning, icp, pricing, gtm, strengths, weaknesses, citations):
    return dict(competitor=competitor, kind=kind, positioning=positioning, icp=icp, pricing=pricing,
                gtm=gtm, strengths=strengths, weaknesses=weaknesses, citations=citations)


# ---------------------------------------------------------------- Voice AI
VOICE_SUMMARY = """\
**Bottom line:** voice AI for customer service is real, funded and moving fast, but the money is \
splitting into two very different businesses. Enterprise platforms (Sierra, Parloa, PolyAI) sell \
large annual contracts to big enterprises [F43] [F39]. Developer platforms (Vapi, Retell) sell minutes at \
$0.05-0.31 each to builders. A new entrant has to pick one side.

**What we found**

- **Capital is concentrating at the top.** Sierra raised $950M at over $15B [F41] and Parloa $350M \
at $3B [F33], with Parloa's valuation tripling in seven months [F35]. Deepgram reached $1.3B on the \
infrastructure side [F7].
- **Revenue is real, not just hype.** Sierra passed $150M ARR [F45]; Parloa passed $50M with 150% net \
revenue retention [F36]. Both are company figures, not audited.
- **The market size is uncertain.** Estimates range from $14-20B by 2030 [F3] to $27B by 2032 [F2]; \
neither has a primary source we could check, so treat them as direction, not fact.
- **Reliability is the open problem.** The best model still fails about 31% of realistic support \
calls [F18], although benchmark scores jumped 12 points in eight weeks [F19]. Buyers are told to \
start with one high-volume intent and prove it [F21].
- **Pricing pain shows up in reviews on both sides.** PolyAI buyers want one simple price [F29]; \
Retell and Vapi users say real spend rises faster than the headline rate [F55] [F64].

**Gaps worth a PM's attention**

1. **Testing and QA for voice agents** is becoming its own category (Coval raised $28M for it) [F12], \
and Parloa now pitches itself as the layer for testing and optimizing agents [F40].
2. **Predictable pricing** for mid-market buyers sits between $0.05/min developer tools and \
$150K/year enterprise contracts [F31] [F15].
3. **Model choice:** platforms tied to one model fall behind within a quarter [F20].

_Confidence:_ funding and pricing-page facts are well sourced. Market sizes and competitor-written \
pricing estimates are marked weak in the Evidence tab.
"""

VOICE_MARKET = """\
## Size and growth

Published estimates disagree. One analyst listing puts voice agents at $2.32B in 2025 [F1], growing \
to $27.45B by 2032 [F2]. Analysts quoted by TechCrunch say $14-20B by 2030 [F3]. Forecasts from \
Gartner (80% of common service issues resolved autonomously by 2029) [F5] and Cisco (68% of \
interactions by 2028) [F6] point the same way. The economic pitch is simple: a human-handled call \
costs about $7, versus cents per minute for an AI agent [F4], though that framing comes from vendors.

## Where the money goes

- **Platforms:** Sierra [F41], Parloa [F33], Vapi [F57].
- **Infrastructure:** Deepgram ($130M, and it bought OfOne for restaurant ordering) [F7] [F8]; \
Modulate [F11] and Rime [F13] in speech models; Sesame, ElevenLabs and Gradium raised large rounds in \
2025 [F10].
- **Tooling:** Coval, for stress-testing voice agents [F12].

## How the market is structured

The market splits into managed enterprise platforms, which lead on revenue per customer, and \
developer platforms, which lead on call volume [F14].

- **Developer pricing:** $0.05-0.31 per minute [F15], with all-in APIs near $0.08/min [F16].
- **Enterprise pricing:** annual contracts, often quote-only [F17].

## Trends to watch

- **Reliability over latency.** The top model fails about 31% of realistic calls [F18], but scores \
are rising fast [F19].
- **Model lock-in risk.** Platforms tied to one model age quickly [F20].
- **Regulation.** The FCC proposed limits on offshore customer-service calls [F22], which could push \
more volume to automation.
- **Public failures.** Taco Bell pulled its drive-thru voice AI test after a viral mistake [F23], and \
enterprise buyers remember it.

## How buyers buy

Start with one high-volume intent, prove containment and clean escalation to a human, then \
expand [F21].
"""

VOICE_COMP = """\
Five competitors were profiled: three enterprise platforms and two developer platforms.

- **Sierra** is the category leader by capital and logos: over $15B valuation [F41], 40% of the \
Fortune 50 [F43], over $150M ARR [F45]. It sells relationship-managing agents, not just deflection \
[F46].
- **Parloa** grows through partners. SAP invested and resells it in Service Cloud [F37], with \
Microsoft, OpenAI, Five9 and Epic alongside [F38]. Its customers include Fortune 200 firms such as \
Allianz and Swiss Life [F39].
- **PolyAI** leads on voice quality [F28] for banking, retail, hospitality and travel [F26]. Pricing \
is per minute and unpublished [F30], estimated by a competitor at about $150K a year [F31].
- **Retell AI** is the most transparent on price: $0.07-0.31/min, $10 free credits, and 20 \
concurrent calls included [F48] [F49] [F50]. It is SOC 2 and HIPAA-ready [F53].
- **Vapi** is developer middleware with over 1 million developers and 1 billion calls [F59]. It \
charges a $0.05/min fee plus model costs [F62], and HIPAA is a $2,000/month add-on [F63].

**Read-across:** enterprise players compete on outcomes, integrations and trust. Developer players \
compete on price, speed to production (Amazon Ring went live on Vapi in two weeks [F61]) and \
flexibility. Price predictability is a weak spot on both sides [F29] [F55].
"""

VOICE_MATRIX = [
    row("Sierra", "Enterprise platform", "Agents that manage long-term customer relationships, beyond deflection",
        "Fortune 50 and large enterprises in insurance, lending, banking, healthcare, telecom and retail",
        "Not published", "Direct enterprise sales; $150M+ ARR (Feb 2026)",
        "Logos (40% of Fortune 50), fast launches (Nordstrom in 5 weeks), $950M raise",
        "Price not public; built for very large buyers", ["F41", "F43", "F44", "F45", "F46", "F47"]),
    row("Parloa", "Enterprise platform", "Management layer to deploy, test and optimize AI agents on any stack",
        "Fortune 200 (Allianz, Booking, Swiss Life, SAP)", "Not published",
        "Partner-led: SAP Service Cloud, Microsoft, OpenAI, Five9, Epic",
        "Partner distribution, 150% net revenue retention, $560M+ raised",
        "Price not public; depends on partner channels", ["F33", "F36", "F37", "F38", "F39", "F40"]),
    row("PolyAI", "Enterprise platform", "Most lifelike voice agents for enterprise",
        "Banking, retail, hospitality, travel, utilities, healthcare", "Per minute, unpublished; ~$150K/yr estimate (competitor)",
        "Direct enterprise sales", "Natural-sounding voice; support and SLA bundled in price",
        "Opaque, variable pricing; very few public reviews", ["F25", "F26", "F28", "F29", "F31", "F32"]),
    row("Retell AI", "Developer platform", "Build, deploy and manage human-sounding voice agents",
        "Developers and builders; Enterprise tier for regulated buyers", "$0.07-0.31/min, $10 free credits, custom Enterprise",
        "Self-serve, product-led", "Transparent pricing, SOC 2 and HIPAA-ready, free start",
        "Real spend climbs above headline rate", ["F48", "F49", "F50", "F52", "F53", "F55"]),
    row("Vapi", "Developer platform", "Voice AI middleware linking LLMs to speech engines",
        "1M+ developers; strongest in financial services, healthcare, insurance", "$0.05/min hosting + model costs; HIPAA $2,000/mo",
        "Self-serve developer community; $72M raised", "Scale (1B calls), speed to production, model choice",
        "HIPAA price changes and support complaints", ["F57", "F58", "F59", "F60", "F62", "F63", "F64"]),
]

VOICE_CANDIDATES = [
    {"name": "Sierra", "kind": "direct", "why": "Category leader in enterprise customer-service agents"},
    {"name": "Parloa", "kind": "direct", "why": "Enterprise voice agents sold through SAP and other partners"},
    {"name": "PolyAI", "kind": "direct", "why": "Voice-first enterprise contact-center agents"},
    {"name": "Retell AI", "kind": "direct", "why": "Developer platform with transparent per-minute pricing"},
    {"name": "Vapi", "kind": "direct", "why": "Largest developer platform by calls"},
    {"name": "Cognigy", "kind": "direct", "why": "Enterprise conversational AI platform (not profiled at Quick depth)"},
    {"name": "Deepgram", "kind": "adjacent", "why": "Speech infrastructure and voice agent API"},
]

VOICE = {
    "brief": {"industry": "Voice AI", "segment": "AI voice agents for customer service and contact centers",
              "angle": "building_product", "customer": {"size": ["Mid-market", "Enterprise"], "model": "B2B"},
              "region": "Global", "horizon_months": 24, "depth": "quick",
              "modules": ["market_research", "competitors"], "known_competitors": [], "notes": "Hand-run report, 2026-11-30"},
    "competitor_candidates": VOICE_CANDIDATES,
    "approved_competitors": ["Sierra", "Parloa", "PolyAI", "Retell AI", "Vapi"],
    "findings": load(market_voice.FINDINGS, "comp_voice.json"),
    "reports": [
        {"module": "summary", "title": "Voice AI agents for customer service: market and competitors",
         "markdown": VOICE_SUMMARY, "data": {"open_questions": [
             "Which customer-service intents have the highest call volume and the lowest risk to automate first?",
             "What do mid-market contact centers pay today per resolved call, and would they switch for a fixed price?",
             "How do buyers test a voice agent before launch, and who owns that work?",
             "Will the FCC onshoring proposal widen beyond communications providers?",
         ]}},
        {"module": "market_research", "title": "Market research", "markdown": VOICE_MARKET, "data": {}},
        {"module": "competitors", "title": "Competitor analysis", "markdown": VOICE_COMP, "data": {"matrix": VOICE_MATRIX}},
    ],
}

# ---------------------------------------------------------------- Test management
TM_SUMMARY = """\
**Bottom line:** test management is a mature, crowded and cheap market where AI test-case \
generation has become table stakes [F4]. The real fight is over where tests live: inside Jira \
(Zephyr, Xray) or in a standalone hub (TestRail, Qase) [F3]. Large vendors are buying AI and code \
context to get ahead [F16] [F19].

**What we found**

- **Every serious tool now generates test cases with AI.** TestRail [F25], Zephyr [F31], Xray [F37], \
Qase [F49] and BrowserStack [F54] all ship it, so it no longer sets anyone apart.
- **AI is moving into the developer's tools.** Zephyr [F32] and Qase [F48] offer MCP servers, so \
test data can be queried from AI assistants. Qase gives its MCP server away on every plan [F48].
- **Prices are low and per seat.** Entry plans run $7-40 per user per month [F11]; TestRail is \
$38-76 per seat [F22], and a median TestRail buyer pays about $20,500 a year [F24]. TestLink is still \
free [F8].
- **AI is starting to be metered.** Qase charges $0.40 per AI credit beyond its allowance [F50], an \
early sign of usage-based pricing on top of seats.
- **Consolidation is under way.** Tricentis bought Tabnine on 2026-07-30 for code context in its \
testing agents [F16] [F17].

**Gaps worth a PM's attention**

1. **Beyond generation:** tools make test cases, but few prove which tests matter. Xray's test-plan \
summarizer [F40] and script generation from manual tests [F39] hint at the next step.
2. **Setup pain:** Jira-native tools are praised for fit but criticized for complex setup [F43] and \
navigation [F35].
3. **Trust after acquisitions:** one TestRail reviewer says the product got worse after it was bought \
[F27], which leaves room for an independent player.

_Confidence:_ product and pricing facts come mostly from vendor pages and marketplaces. Market sizes \
are third-party and weak. Two key sources (TestRail and BrowserStack) are written by competitors, \
which the Evidence tab notes.
"""

TM_MARKET = """\
## Size and growth

Test management software is forecast at $6.25B by 2035 (16.8% a year) [F1], inside a wider \
AI-enabled testing market forecast at $36B by 2032 [F2]. Both figures are quoted second-hand, so treat \
them as direction only.

## How the market is structured

The main split is Jira-native tools versus standalone hubs that connect to many trackers [F3]. G2's \
top five for 2026 are BrowserStack, Tuskr, Qase, Panaya and Kualitee [F12], a mix of large suites, \
cheap SMB tools and an ERP specialist [F13]. AI test automation tools such as Katalon, mabl and \
testRigor increasingly overlap test management [F15].

## Pricing

Most tools charge per user per month: about $7-40 for entry plans and $30-200 for teams [F11].

- **Low end:** TestLink is free [F8], Tuskr is $9-29 per user [F7], and Zephyr starts at $10/month \
for 10 users [F5].
- **Mid-market:** TestCollab and TestMonitor run $35-45 per user [F9].
- **Flat team bundles:** Testpad $59-299/month [F6], Testmo from $99/month [F10].

## Trends to watch

- **AI test-case generation is table stakes** [F4], with AI assistants reaching free tiers too [F14].
- **Vendors are buying code context** to make testing agents useful: Tricentis bought Tabnine \
[F16] [F17] and claims large accuracy gains [F18] (vendor claims, untested).
- **Consolidation** by Tricentis and SmartBear [F19].
"""

TM_COMP = """\
Five competitors were profiled: two Jira-native tools, two standalone hubs and one suite.

- **TestRail** is the independent, platform-agnostic hub [F20] for mid-size and large QA teams \
[F21]. It costs $38-76 per seat [F22], with a $22 plan for small teams [F23]. Reviews are split, \
from good value [F26] to worse since the buyout [F27].
- **Zephyr (SmartBear)** is, by SmartBear's account, the bestselling Jira-native option [F28], with cloud and on-prem \
deployment [F29]. It has AI test generation through Rovo [F31] and an MCP integration [F32], rated \
4.1/5 from 495 reviews [F33]. SmartBear also sells QMetry as a standalone tool [F34].
- **Xray** is Jira-native and AI-powered [F36], with test generation [F37], script generation \
[F39] and a test-plan summarizer [F40]. It is rated 4.3/5 from 556 reviews [F41]. Users like the Jira \
fit [F42] but find setup complex [F43].
- **Qase** is a standalone hub with 35+ integrations [F44] at $35-42 per user [F45]. In June 2026 it \
grew its free plan to 4 seats [F46], retired its Startup plan [F47] and made its MCP server free on \
every plan [F48]. AI credits beyond the allowance cost $0.40 each [F50].
- **BrowserStack Test Management** is part of a broader testing suite [F53], with a separate Jira \
product [F52] and AI agents for test generation [F54]. Teams start at $99/month [F55]; it is best \
value for teams already on BrowserStack [F57].

**Read-across:** AI generation is everywhere, so differentiation is moving to where tests live \
(Jira or standalone), AI access from developer tools (MCP), and bundling with automation and device \
clouds.
"""

TM_MATRIX = [
    row("TestRail", "Standalone hub", "Independent, platform-agnostic test management hub",
        "Medium-to-large global QA teams", "$38-76/seat/mo; $22/user for 5 or fewer; median ~$20.5K/yr",
        "Direct and self-serve", "Traceability, integrations, AI generation from requirements",
        "Mixed reviews since acquisition", ["F20", "F21", "F22", "F23", "F24", "F25", "F27"]),
    row("Zephyr (SmartBear)", "Jira-native", "Bestselling Jira-native test management and automation",
        "Jira teams, from small to enterprise (on-prem option)", "From $10/mo for 10 users; Advanced from $30/mo for 10",
        "Atlassian Marketplace; SmartBear suite (QMetry)", "Rovo AI generation, MCP integration, deployment choice",
        "Navigation less intuitive than fully native tools (competitor view)", ["F5", "F28", "F29", "F31", "F32", "F33", "F35"]),
    row("Xray", "Jira-native", "Jira-native test management powered by AI",
        "Teams already on Jira", "Tiered on Atlassian Marketplace (Standard, Advanced)",
        "Atlassian Marketplace", "AI test and script generation, test-plan summaries, 4.3/5 rating",
        "Complex initial setup", ["F36", "F37", "F39", "F40", "F41", "F43"]),
    row("Qase", "Standalone hub", "Modern standalone hub with 35+ integrations and AI",
        "Startups to large engineering orgs", "Free (4 seats); Teams $35-42/user/mo; AI credits $0.40",
        "Product-led with a free tier", "Free MCP server, generous free plan, AI generation",
        "AI usage metered beyond allowance", ["F44", "F45", "F46", "F48", "F49", "F50", "F51"]),
    row("BrowserStack Test Management", "Suite", "AI-powered unified platform inside a broad testing suite",
        "Teams of all sizes, best for existing BrowserStack users", "Team from $99/mo; Team Pro $199/mo",
        "Cross-sell to BrowserStack's testing customers", "AI agents, suite bundling, large review base (4.4 on G2)",
        "Best value only inside the BrowserStack ecosystem", ["F52", "F53", "F54", "F55", "F56", "F57"]),
]

TM_CANDIDATES = [
    {"name": "TestRail", "kind": "direct", "why": "Best-known standalone test management hub"},
    {"name": "Zephyr (SmartBear)", "kind": "direct", "why": "Bestselling Jira-native test management"},
    {"name": "Xray", "kind": "direct", "why": "Leading Jira-native alternative"},
    {"name": "Qase", "kind": "direct", "why": "Fast-growing modern standalone hub"},
    {"name": "BrowserStack Test Management", "kind": "direct", "why": "Suite vendor, top of G2 for 2026"},
    {"name": "Tuskr", "kind": "direct", "why": "Low-cost SMB option in G2's top five (not profiled at Quick depth)"},
    {"name": "Tricentis qTest", "kind": "adjacent", "why": "Enterprise quality suite, now with Tabnine"},
]

TM = {
    "brief": {"industry": "Test management platforms", "segment": "Test case management for software QA teams",
              "angle": "building_product", "customer": {"size": ["SMB", "Mid-market", "Enterprise"], "model": "B2B"},
              "region": "Global", "horizon_months": 24, "depth": "quick",
              "modules": ["market_research", "competitors"], "known_competitors": [], "notes": "Hand-run report, 2026-11-30"},
    "competitor_candidates": TM_CANDIDATES,
    "approved_competitors": ["TestRail", "Zephyr (SmartBear)", "Xray", "Qase", "BrowserStack Test Management"],
    "findings": load(market_testmgmt.FINDINGS, "comp_testmgmt.json"),
    "reports": [
        {"module": "summary", "title": "Test management platforms: market and competitors",
         "markdown": TM_SUMMARY, "data": {"open_questions": [
             "Do QA leads pick tools by Jira fit first, or by AI features?",
             "Would teams pay per AI use on top of seats, as Qase now charges?",
             "Which tests do teams wish they could drop, and how do they decide today?",
             "Where do developers want test data: in Jira, in the IDE through MCP, or both?",
         ]}},
        {"module": "market_research", "title": "Market research", "markdown": TM_MARKET, "data": {}},
        {"module": "competitors", "title": "Competitor analysis", "markdown": TM_COMP, "data": {"matrix": TM_MATRIX}},
    ],
}


def check(report: dict) -> None:
    import re
    refs = {f["ref"] for f in report["findings"]}
    text = " ".join(r["markdown"] for r in report["reports"])
    cited = set(re.findall(r"\[(F\d+)\]", text))
    for r in report["reports"]:
        for m in r["data"].get("matrix", []):
            cited |= set(m["citations"])
    missing = cited - refs
    assert not missing, f"cited but missing: {sorted(missing)}"
    print(f"{report['brief']['industry']}: {len(refs)} findings, {len(cited)} cited")


if __name__ == "__main__":
    out = HERE.parents[2] / "backend" / "app" / "sample_reports"
    for name, rep in [("voice-ai", VOICE), ("test-management", TM)]:
        check(rep)
        (out / f"{name}.json").write_text(json.dumps(rep, indent=1, ensure_ascii=False))
