MM = ("https://www.marketsandmarkets.com/Market-Reports/voice-agents-market-174295232.html", "Voice Agents Market (MarketsandMarkets)")
EESEL = ("https://www.eesel.ai/blog/best-ai-voice-agents", "The 8 best AI voice agents in 2026 (eesel)")
VAPI = ("https://siliconangle.com/2026/05/12/vapi-nabs-50m-make-voice-ai-human/", "Vapi nabs $50M (SiliconANGLE)")
DG = ("https://techcrunch.com/2026/01/13/deepgram-raises-130m-at-1-3b-valuation-and-buys-a-yc-ai-startup", "Deepgram raises $130M at $1.3B valuation (TechCrunch)")
VF = ("https://www.voiceflow.com/blog/agentic-ai-in-the-contact-center-2026-landscape", "Agentic AI in the contact center: 2026 landscape (Voiceflow)")
MOD = ("https://siliconangle.com/2026/09/28/voice-ai-startup-modulate-raises-25m-to-bring-audio-native-models-to-more-developers/", "Modulate raises $25M (SiliconANGLE)")
COVAL = ("https://dealroom.co/news/135855-coval-raises-28m-series-a-to-stress-test-voice-ai-agents/", "Coval raises $28M Series A (Dealroom)")
RIME = ("https://www.cmswire.com/customer-experience/rime-lands-24m-series-a-to-scale-voice-ai/", "Rime lands $24M Series A (CMSWire)")

def F(claim, type_, src, quote, date="", conf="medium", entity="", module="market_research"):
    return {"claim": claim, "type": type_, "entity": entity, "module": module,
            "sources": [{"url": src[0], "title": src[1], "quote": quote, "fetched_at": "2026-11-30"}],
            "date_of_fact": date, "confidence": conf}

FINDINGS = [
    F("The voice agents market was about $2.32B in 2025 (analyst listing with no primary source shown).", "market_size", MM, "valued at approximately USD 2,320 million in 2025", "2025", "low"),
    F("The same listing forecasts $27.45B by 2032, a 42% CAGR from 2026; APAC is the fastest-growing region at 44%.", "market_size", MM, "expected to grow to USD 27,450 million by 2032", "2032", "low"),
    F("Analysts cited by TechCrunch put voice AI at $14-20B by 2030, growing over 30% a year; this conflicts with the $27.45B-by-2032 estimate.", "market_size", DG, "become a $14-$20 billion market by 2030", "2026-01", "medium"),
    F("A human-handled inbound call costs about $7.16 versus $0.07-0.15 per minute for voice AI (vendor-sourced framing).", "trend", MM, "Handling an inbound call costs an average of USD 7.16 with a human agent", "", "low"),
    F("Gartner expects agentic AI to autonomously resolve 80% of common customer service issues by 2029.", "trend", VF, "Gartner expects agentic AI to autonomously resolve 80% of common customer service issues by 2029", "2029", "medium"),
    F("Cisco expects agentic AI to handle 68% of customer service interactions by 2028.", "trend", VF, "on track to handle 68% of customer service and support interactions by 2028", "2028", "medium"),
    F("Deepgram raised a $130M Series C led by AVP at a $1.3B valuation, with Twilio and SAP among new investors.", "funding", DG, "raised $130 million in a Series C round led by AVP at a $1.3 billion valuation", "2026-01-13", "high", "Deepgram"),
    F("Deepgram acquired YC-backed OfOne, a voice ordering product for quick-service restaurants.", "acquisition", DG, "acquired Y Combinator-backed OfOne, which built a voice AI-powered solution for quick-service restaurants", "2026-01-13", "high", "Deepgram"),
    F("More than 1,300 organizations use Deepgram's voice AI products, and it was cash-flow positive in 2025.", "product", DG, "more than 1,300 organizations use its voice AI products and models", "2026-01", "medium", "Deepgram"),
    F("Earlier mega-rounds set the bar: Sesame $250M Series B (Oct 2025), ElevenLabs $180M Series C at $3.3B (Jan 2025), Gradium $70M seed (Dec 2025).", "funding", DG, "$250 million Series B", "2025", "medium"),
    F("Modulate raised $25M to bring audio-native models to more developers.", "funding", MOD, "voice AI startup Modulate raises $25M to bring audio native models to more developers", "2026-09-28", "medium", "Modulate"),
    F("Coval raised a $28M Series A to stress-test voice AI agents: testing and QA for voice agents is becoming its own segment.", "funding", COVAL, "Coval raises $28M Series A to stress test voice AI agents", "2026", "medium", "Coval"),
    F("Rime raised a $24M Series A for voice AI (text-to-speech models).", "funding", RIME, "Rime lands $24M Series A to scale voice AI", "2026", "medium", "Rime"),
    F("The market splits into managed enterprise platforms (PolyAI, Parloa, Cognigy), which lead on revenue per customer, and developer platforms (Vapi, Retell, Bland), which grow fastest by call volume.", "positioning", MM, "Managed enterprise platforms (PolyAI, Parloa, Cognigy) lead by revenue per customer", "", "low"),
    F("Developer-platform pricing clusters around $0.05-0.31 per minute: Vapi charges a $0.05/min hosting fee plus pass-through model costs; Retell lists $0.07-0.31/min.", "pricing", EESEL, "It charges a $0.05-a-minute hosting fee", "2026-09", "medium"),
    F("All-in voice agent APIs price near $0.08/min: ElevenLabs Agents about $0.08 per included minute, Deepgram Voice Agent API $4.50/hour ($0.075/min).", "pricing", EESEL, "Pricing is $4.50 an hour, or $0.075 a minute, with the LLM and voice included", "2026-09", "medium"),
    F("Enterprise platforms sell on annual contracts: Synthflow from $30,000/year; PolyAI and Parloa are quote-only.", "pricing", EESEL, "From $30,000/yr", "2026-09", "low"),
    F("Reliability, not latency, is now the bottleneck: even the best model still fails about 31% of realistic support calls.", "trend", EESEL, "even the best model still fails about 31% of realistic support calls", "2026-09-29", "medium"),
    F("Benchmarks move fast: the top tau-Voice support score went from 56.5% to 68.6% in about eight weeks.", "trend", EESEL, "jumped from 56.5% to 68.6% in about eight weeks", "2026-09", "medium"),
    F("Model lock-in is a buying risk: platforms tied to one model fall behind quickly.", "trend", EESEL, "a platform that ties you to one model will be behind within a quarter", "2026-09", "low"),
    F("Buyers are advised to start with one high-volume intent and prove containment and clean escalation before expanding.", "buyer", VF, "Start with one high-volume intent, prove containment and clean escalation, then expand.", "2026-08", "medium"),
    F("The FCC adopted an NPRM (CG Docket 26-52) proposing limits on offshore customer-service call volume, initially for communications providers.", "regulation", VF, "Improving Customer Service and Protecting Consumers through Onshoring", "2026-03-26", "medium"),
    F("Public failures shape enterprise caution: Taco Bell withdrew its drive-thru voice AI test after a customer ordered 18,000 water cups.", "trend", DG, "Taco Bell withdrew its voice AI experiment", "2025", "medium", "Taco Bell"),
    F("Vapi reports more than 1 billion calls and over 1 million developers, strongest in financial services, healthcare, insurance and automotive.", "product", VAPI, "more than 1 billion calls made", "2026-05-12", "medium", "Vapi"),
]
