"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useMemo, useState } from "react";
import { api, uploadDocument, type Brief, type ModuleId, type Options, type Plan, type Run, type UploadedDoc, type Usage } from "@/lib/api";

const MODULES: { id: ModuleId; label: string; hint: string }[] = [
  { id: "market_research", label: "Market", hint: "Market size, growth, drivers, segments, regulation" },
  { id: "competitors", label: "Competitors", hint: "Direct, indirect and emerging; star product and valuation" },
  { id: "features", label: "Features", hint: "Feature matrix: table stakes, differentiators, emerging" },
  { id: "customers", label: "Customers", hint: "Pains, praise and complaints, quoted from real users" },
  { id: "pricing", label: "Pricing", hint: "Price points, packaging and free tiers per competitor" },
  { id: "news", label: "News", hint: "Funding, acquisitions, launches of the last 12 months" },
  { id: "opportunities", label: "Opportunities", hint: "Gaps and ideas, scored on the evidence behind them" },
  { id: "fit_check", label: "Your product: Fit Check", hint: "Where your product sits; needs a name, URL or document" },
];
const DEFAULT_MODULES: ModuleId[] = ["market_research", "competitors", "features", "customers", "pricing", "news", "opportunities"];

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
    modules: (params.get("modules")?.split(",") as Brief["modules"]) ?? DEFAULT_MODULES,
    known_competitors: [],
    notes: "",
    product_name: "",
    product_url: "",
    product_description: "",
    document_ids: [],
  });
  const [docs, setDocs] = useState<UploadedDoc[]>([]);
  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState("");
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

  useEffect(() => {
    api<UploadedDoc[]>("/documents").then(setDocs).catch(() => {});
  }, []);

  async function onFiles(files: FileList | null) {
    if (!files?.length) return;
    setUploading(true);
    setUploadError("");
    for (const file of Array.from(files)) {
      try {
        const doc = await uploadDocument(file);
        setDocs((d) => [doc, ...d]);
        setBrief((b) => ({
          ...b,
          document_ids: [...b.document_ids, doc.id],
          modules: b.modules.includes("fit_check") ? b.modules : [...b.modules, "fit_check"],
        }));
      } catch (e: any) {
        setUploadError(e.message);
      }
    }
    setUploading(false);
  }

  const hasProduct = Boolean(brief.product_name.trim() || brief.product_url.trim() || brief.product_description.trim() || brief.document_ids.length);

  const finalBrief = useMemo<Brief>(
    () => ({
      ...brief,
      segment: customSegment.trim() || brief.segment,
      known_competitors: knownText.split(",").map((s) => s.trim()).filter(Boolean),
      product_name: brief.product_name.trim(),
      product_url: brief.product_url.trim(),
      product_description: brief.product_description.trim(),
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
          <div className="label">Your product (optional)</div>
          <p className="muted small" style={{ marginTop: 0 }}>
            Add it to get a Fit Check tab and opportunities tuned to you. Documents stay in your workspace and only go to open-weight models.
          </p>
          <div className="grid2">
            <input placeholder="Product name" value={brief.product_name} onChange={(e) => set({ product_name: e.target.value })} />
            <input placeholder="Product website, e.g. acme.com" value={brief.product_url} onChange={(e) => set({ product_url: e.target.value })} />
          </div>
          <textarea
            style={{ marginTop: 8 }}
            rows={2}
            placeholder="One or two lines on what it does and who it is for"
            value={brief.product_description}
            onChange={(e) => set({ product_description: e.target.value })}
          />
        </div>
        <div>
          <div className="label">Documents (optional): strategy docs, PRDs, analyst notes</div>
          <label className="btn ghost" style={{ cursor: uploading ? "wait" : "pointer" }}>
            {uploading ? "Reading..." : "Upload PDF, Word, PowerPoint or Markdown"}
            <input
              type="file"
              multiple
              accept=".pdf,.docx,.pptx,.md,.markdown,.txt"
              style={{ display: "none" }}
              onChange={(e) => {
                onFiles(e.target.files);
                e.target.value = "";
              }}
            />
          </label>
          {uploadError && <p className="error small">{uploadError}</p>}
          {docs.length > 0 && (
            <ul style={{ margin: "10px 0 0", padding: 0, listStyle: "none" }}>
              {docs.map((d) => {
                const on = brief.document_ids.includes(d.id);
                return (
                  <li key={d.id} className="row small" style={{ padding: "4px 0" }}>
                    <label className="row" style={{ gap: 8 }}>
                      <input
                        type="checkbox"
                        checked={on}
                        style={{ width: "auto" }}
                        onChange={() => set({ document_ids: on ? brief.document_ids.filter((x) => x !== d.id) : [...brief.document_ids, d.id] })}
                      />
                      {d.filename} <span className="muted">· {Math.round(d.chars / 1000)}K characters</span>
                    </label>
                    <button
                      type="button"
                      className="ghost"
                      style={{ padding: "2px 8px" }}
                      onClick={() =>
                        api(`/documents/${d.id}`, { method: "DELETE" }).then(() => {
                          setDocs((all) => all.filter((x) => x.id !== d.id));
                          set({ document_ids: brief.document_ids.filter((x) => x !== d.id) });
                        })
                      }
                    >
                      Delete
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </div>
      </div>

      <div className="card stack">
        <div>
          <div className="label">What to run (one tab per agent)</div>
          <div className="grid2">
            {MODULES.map((m) => {
              const on = brief.modules.includes(m.id);
              const locked = m.id === "fit_check" && !hasProduct;
              return (
                <button
                  key={m.id}
                  type="button"
                  className="chip"
                  aria-pressed={on && !locked}
                  disabled={locked}
                  title={locked ? "Add your product name, website or a document first" : undefined}
                  style={{ borderRadius: 10, textAlign: "left", padding: 12, display: "block" }}
                  onClick={() => set({ modules: on ? brief.modules.filter((x) => x !== m.id) : [...brief.modules, m.id] })}
                >
                  <strong>{m.label}</strong>
                  <div className="muted small">{m.hint}</div>
                </button>
              );
            })}
          </div>
          <div className="row" style={{ marginTop: 8 }}>
            <button type="button" className="ghost small" style={{ padding: "4px 10px" }} onClick={() => set({ modules: [...DEFAULT_MODULES, ...(hasProduct ? ["fit_check" as ModuleId] : [])] })}>
              Select all
            </button>
            <button type="button" className="ghost small" style={{ padding: "4px 10px" }} onClick={() => set({ modules: ["market_research", "competitors"] })}>
              Just market and competitors
            </button>
          </div>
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
            {plan.plan.added.map((a) => <li key={a} className="muted">{a}</li>)}
            {plan.plan.checkpoint && <li>Pause for your review of the competitor list</li>}
            <li>Write the reports and a one-page summary, every claim linked to its source</li>
          </ul>
          <div className="row small">
            <span>About {plan.plan.minutes} minutes</span>
            <span className="muted">·</span>
            <span className="muted">~{Math.round(plan.plan.estimate_tokens / 1000)}K free-tier tokens</span>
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
