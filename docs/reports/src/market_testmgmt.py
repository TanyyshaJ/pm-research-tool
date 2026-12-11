TR = ("https://www.testrail.com/blog/tricentis-competitors/", "Tricentis competitors (TestRail blog, a competitor's own view)")
BS = ("https://www.browserstack.com/guide/ai-test-case-management-tools", "AI test case management tools (BrowserStack guide, vendor-written)")
G2 = ("https://learn.g2.com/best-test-management-tools", "Best test management tools 2026 (G2 Learn)")
TAB = ("https://dealroom.co/news/142212-tricentis-buys-ai-coding-platform-tabnine-to-power-its-testing-agents/", "Tricentis buys Tabnine to power its testing agents (Dealroom)")


def F(claim, type_, src, quote="", date="", conf="medium", entity="", module="market_research"):
    return {"claim": claim, "type": type_, "entity": entity, "module": module,
            "sources": [{"url": src[0], "title": src[1], "quote": quote, "fetched_at": "2026-11-30"}],
            "date_of_fact": date, "confidence": conf}


FINDINGS = [
    F("Test management software is forecast to reach $6.25B by 2035 at a 16.78% CAGR (Market Research Future, quoted by G2; primary report not checked).", "market_size", G2, "$6.25 billion by 2035, with a CAGR of 16.78%.", "2035", "low"),
    F("The wider AI-enabled testing market is forecast at $35.96B by 2032, growing 22.3% a year (MarketsandMarkets, quoted by BrowserStack).", "market_size", BS, "$35.96 billion by 2032, growing at a 22.3% CAGR.", "2032", "low"),
    F("The main positioning split is Jira-native tools (Zephyr, Xray, BrowserStack TM for Jira) versus standalone hubs (TestRail, Qase, Testmo) that connect to many trackers.", "positioning", TR, "", "2026-01-23", "medium"),
    F("AI test-case generation from requirements or issues is now table stakes: TestRail, Tuskr, TestCollab, Kualitee, Qase and BrowserStack all ship it.", "trend", BS, "", "2026-06-17", "medium"),
    F("Zephyr (SmartBear) is Jira-native, from $10/month for 10 users (Standard) and $30/month for 10 users (Advanced), with cloud, bring-your-own-cloud, on-prem and Data Center options.", "pricing", TR, "", "2026-01-23", "medium", "Zephyr"),
    F("Testpad is checklist-driven manual testing with no automation integrations: $59/month for 3 testers, $119 for 10, $299 for 25.", "pricing", TR, "Essential: 3 testers, $59 per month", "2026-01-23", "medium", "Testpad"),
    F("Tuskr prices at $9, $15 and $29 per user per month with a 5-user minimum, and includes AI test-case generation.", "pricing", TR, "", "2026-01-23", "medium", "Tuskr"),
    F("TestLink remains the free, open-source option, which anchors the low end of the market.", "pricing", TR, "", "2026-01-23", "medium", "TestLink"),
    F("TestCollab ($35-45 per user per month, QA Copilot) and TestMonitor (UAT focus, from $39 per user per month) compete in the mid-market.", "pricing", TR, "", "2026-01-23", "low"),
    F("Testmo is not AI-first and starts at $99/month for 10 users.", "pricing", BS, "Testmo starts at $99/month for 10 users.", "2026-06-17", "medium", "Testmo"),
    F("Pricing is mostly per user per month: entry plans run about $7-40 and team plans $30-200, with flat team bundles at BrowserStack, Testpad and Testmo.", "pricing", TR, "", "2026", "medium"),
    F("G2's top five test management tools for 2026 are BrowserStack, Tuskr, Qase, Panaya and Kualitee.", "positioning", G2, "", "2026-06-26", "medium"),
    F("Panaya targets enterprise ERP change testing, a niche separate from software QA teams.", "positioning", G2, "", "2026-06-26", "medium", "Panaya"),
    F("Kualitee has an AI assistant named Hootie that generates test cases from feature descriptions, plus a free Growth tier.", "product", G2, "", "2026-06-26", "medium", "Kualitee"),
    F("AI test automation tools sit next to test management and increasingly overlap it: Katalon, mabl, testRigor, Sauce Labs, HeadSpin and Tricentis qTest with Tosca Copilot.", "positioning", BS, "", "2026-06-17", "medium"),
    F("Tricentis acquired Tabnine, an AI coding platform, on 2026-07-30; terms were not disclosed.", "acquisition", TAB, "Tricentis buys AI-coding platform Tabnine to power its testing agents", "2026-07-30", "high", "Tricentis"),
    F("Tabnine's Enterprise Context Engine will be folded into Tricentis's Agentic Quality Engineering Platform: test vendors are buying code context to make AI agents useful.", "trend", TAB, "", "2026-07-30", "medium", "Tricentis"),
    F("Tricentis claims the Tabnine engine gives up to 2x AI accuracy and up to 80% lower token use (vendor claims, not tested).", "product", TAB, "", "2026-07-30", "low", "Tricentis"),
    F("Consolidation is under way: large testing vendors (Tricentis, SmartBear) are buying AI and context tooling instead of building it.", "trend", TAB, "", "2026", "medium"),
]
