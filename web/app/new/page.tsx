"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useMemo, useState } from "react";
import { api, type Brief, type Options, type Plan, type Run, type Usage } from "@/lib/api";

const MODULES: { id: Brief["modules"][number]; label: string; hint: string }[] = [
  { id: "market_research", label: "Market research", hint: "Landscape, trends, funding, buyers" },
  { id: "competitors", label: "Competitor analysis", hint: "Who competes, how they position, price and sell" },
];

function Chips<T extends string>({
  options, value, onChange, multi = false,
}: {
  options: { id: T; label: string }[];
  value: T[];
  onChange: (v: T[]) => void;
  multi?: boolean;
}) {
  return (
    <div className="chips">
      {options.map((o) => {
        const on = value.includes(o.id);
        return (
          <button
            key={o.id}
            type="button"
            className="chip"
            aria-pressed={on}
            onClick={() =>
              onChange(multi ? (on ? value.filter((v) => v !== o.id) : [...value, o.id]) : on ? [] : [o.id])
            }
          >
            {o.label}
          </button>
        );
      })}
    </div>
  );
}

function Intake() {
  const router = useRouter();
  const params = useSearchParams();
  const industry = params.get("industry") ?? "";
  const [options, setOptions] = useState<Options | null>(null);
  const [scanError, setScanError] = useState("");
  const [brief, setBrief] = useState<Brief>({
    industry,
    segment: "",
    angle: params.get("angle") ?? "building_product",
    customer: { size: [], model: "B2B" },
    region: "Global",
    horizon_months: 24,
    depth: "standard",
    modules: (params.get("modules")?.split(",") as Brief["modules"]) ?? ["market_research", "competitors"],
    known_competitors: [],
    notes: "",
  });
  const [customSegment, setCustomSegment] = useState("");
  const [knownText, setKnownText] = useState("");
  const [checkpoint, setCheckpoint] = useState(true);
  const [plan, setPlan] = useState<{ plan: Plan; usage: Usage; affordable: boolean } | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!industry) return;
    api<{ options: Options }>("/intake/scout", { body: { industry } })
      .then((r) => setOptions(r.options))
      .catch((e) => setScanError(e.message));
  }, [industry]);

  const finalBrief = useMemo<Brief>(
    () => ({
      ...brief,
      segment: customSegment.trim() || brief.segment,
      known_competitors: knownText.split(",").map((s) => s.trim()).filter(Boolean),
    }),
    [brief, customSegment, knownText],
  );

  useEffect(() => {
    if (finalBrief.modules.length === 0) {
      setPlan(null);
      return;
    }
    const t = setTimeout(() => {
      api<{ plan: Plan; usage: Usage; affordable: boolean }>("/plan", { body: { brief: finalBrief, checkpoint } })
        .then(setPlan)
        .catch((e) => setError(e.message));
    }, 250);
    return () => clearTimeout(t);
  }, [finalBrief, checkpoint]);

  async function confirm() {
    setBusy(true);
    setError("");
    try {
      const run = await api<Run>("/runs", { body: { brief: finalBrief, checkpoint } });
      router.push(`/runs/${run.id}`);
    } catch (e: any) {
      setError(e.message);
      setBusy(false);
    }
  }

  const set = (patch: Partial<Brief>) => setBrief((b) => ({ ...b, ...patch }));

  return (
    <main className="stack">
      <section>
        <h1>{industry}</h1>
        <p className="muted">
          {options ? options.summary : scanError ? `Couldn't scan this industry: ${scanError}` : "Scanning the industry to suggest a focus..."}
        </p>
      </section>

      <div className="card stack">
        <div>
          <div className="label">Focus</div>
          {options ? (
            <Chips
              options={options.segments.map((s) => ({ id: s, label: s }))}
              value={brief.segment ? [brief.segment] : []}
              onChange={(v) => set({ segment: v[0] ?? "" })}
            />
          ) : (
            <p className="muted small">{scanError ? "Type a focus below." : "Loading options..."}</p>
          )}
          <input
            style={{ marginTop: 8 }}
            placeholder="Something else? Type your own focus"
            value={customSegment}
            onChange={(e) => setCustomSegment(e.target.value)}
          />
        </div>
        <div>
          <div className="label">Your angle</div>
          <Chips
            options={(options?.angles ?? [
              { id: "building_product", label: "Building a product here" },
              { id: "evaluating_entry", label: "Evaluating entry" },
              { id: "competitive_review", label: "Competitive review" },
              { id: "investor_prep", label: "Investor or board prep" },
            ])}
            value={[brief.angle]}
            onChange={(v) => v[0] && set({ angle: v[0] })}
          />
        </div>
        <div className="grid2">
          <div>
            <div className="label">Customers</div>
            <Chips
              multi
              options={(options?.customer_sizes ?? ["SMB", "Mid-market", "Enterprise"]).map((s) => ({ id: s, label: s }))}
              value={brief.customer.size}
              onChange={(v) => set({ customer: { ...brief.customer, size: v } })}
            />
          </div>
          <div>
            <div className="label">Region</div>
            <Chips
              options={(options?.regions ?? ["Global"]).map((s) => ({ id: s, label: s }))}
              value={[brief.region]}
              onChange={(v) => v[0] && set({ region: v[0] })}
            />
          </div>
        </div>
        <div>
          <div className="label">Competitors you already know (optional)</div>
          <input placeholder="Comma separated, e.g. PolyAI, Parloa" value={knownText} onChange={(e) => setKnownText(e.target.value)} />
        </div>
      </div>

      <div className="card stack">
        <div>
          <div className="label">What to run</div>
          <div className="grid2">
            {MODULES.map((m) => {
              const on = brief.modules.includes(m.id);
              return (
                <button
                  key={m.id}
                  type="button"
                  className="chip"
                  aria-pressed={on}
                  style={{ borderRadius: 10, textAlign: "left", padding: 12, display: "block" }}
                  onClick={() => set({ modules: on ? brief.modules.filter((x) => x !== m.id) : [...brief.modules, m.id] })}
                >
                  <strong>{m.label}</strong>
                  <div className="muted small">{m.hint}</div>
                </button>
              );
            })}
          </div>
          <p className="muted small">Feature discovery, priority analysis and market sizing arrive in the next release.</p>
        </div>
        <div>
          <div className="label">Depth</div>
          <Chips
            options={(options?.depths ?? []).map((d) => ({ id: d.id as Brief["depth"], label: `${d.label} · ${d.hint}` }))}
            value={[brief.depth]}
            onChange={(v) => v[0] && set({ depth: v[0] })}
          />
        </div>
        {brief.modules.includes("competitors") && (
          <label className="row small">
            <input type="checkbox" checked={checkpoint} onChange={(e) => setCheckpoint(e.target.checked)} style={{ width: "auto" }} />
            Let me review the competitor list before deep profiles start (recommended)
          </label>
        )}
      </div>

      {plan && (
        <div className="card stack">
          <h2>The plan</h2>
          <ul className="small" style={{ margin: 0, paddingLeft: 18 }}>
            {plan.plan.tasks.filter((t) => t.kind !== "synthesis").map((t) => <li key={t.id}>{t.label}</li>)}
            {plan.plan.checkpoint && <li>Pause for your review of the competitor list</li>}
            <li>Write the reports and a one-page summary, every claim linked to its source</li>
          </ul>
          <div className="row small">
            <span>About {plan.plan.minutes} minutes</span>
            <span className="muted">·</span>
            <span>Free: runs on open models with free quotas</span>
            <span className="muted">·</span>
            <span className="muted">{plan.usage.runs_left_today} of {plan.usage.daily_run_limit} runs left today</span>
          </div>
          {!plan.affordable && (
            <p className="error small">You've used today's free runs. Come back tomorrow, or open one of your earlier reports.</p>
          )}
          {error && <p className="error small">{error}</p>}
          <div className="row">
            <button onClick={confirm} disabled={busy || !plan.affordable || brief.modules.length === 0}>
              {busy ? "Starting..." : "Start research"}
            </button>
            <button className="ghost" onClick={() => router.push("/")}>Back</button>
          </div>
        </div>
      )}
    </main>
  );
}

export default function NewResearch() {
  return (
    <Suspense fallback={<p className="muted">Loading...</p>}>
      <Intake />
    </Suspense>
  );
}
