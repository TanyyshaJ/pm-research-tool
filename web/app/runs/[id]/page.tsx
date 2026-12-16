"use client";

import { use, useCallback, useEffect, useRef, useState } from "react";
import Report from "@/components/Report";
import { api, tokens, type ReportOut, type Run, type RunEvent } from "@/lib/api";

const MODULE_LABEL: Record<string, string> = {
  market_research: "Market",
  competitors: "Competitors",
  features: "Features",
  customers: "Customers",
  pricing: "Pricing",
  news: "News",
  opportunities: "Opportunities",
  fit_check: "Fit Check",
  summary: "Report",
};
const FINISHED = new Set(["done", "failed", "cancelled"]);

function Checkpoint({ run, onDone }: { run: Run; onDone: () => void }) {
  const candidates = run.competitor_candidates ?? [];
  const max = run.plan.tasks.filter((t) => t.kind === "competitor_profile").length;
  const [picked, setPicked] = useState<string[]>(candidates.slice(0, max).map((c) => c.name));
  const [extra, setExtra] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function approve() {
    setBusy(true);
    try {
      const added = extra.split(",").map((s) => s.trim()).filter(Boolean);
      await api(`/runs/${run.id}/approve`, { body: { competitors: [...picked, ...added] } });
      onDone();
    } catch (e: any) {
      setError(e.message);
      setBusy(false);
    }
  }

  return (
    <section className="card stack">
      <div>
        <h2>Check the competitor list</h2>
        <p className="muted small">
          Deep profiles are the most expensive step, so make sure these are the right companies. Up to {max} will be profiled.
        </p>
      </div>
      <ul style={{ margin: 0, padding: 0, listStyle: "none" }}>
        {candidates.map((c) => {
          const on = picked.includes(c.name);
          return (
            <li key={c.name} style={{ padding: "6px 0", borderBottom: "1px solid var(--line)" }}>
              <label className="row" style={{ alignItems: "flex-start", flexWrap: "nowrap" }}>
                <input
                  type="checkbox"
                  checked={on}
                  style={{ width: "auto", marginTop: 4 }}
                  onChange={() => setPicked(on ? picked.filter((p) => p !== c.name) : [...picked, c.name])}
                />
                <span>
                  <strong>{c.name}</strong> {c.kind && <span className="badge">{c.kind}</span>}
                  <div className="muted small">
                    {c.why} {c.website && <a href={c.website} target="_blank" rel="noreferrer">{c.website}</a>}
                  </div>
                </span>
              </label>
            </li>
          );
        })}
      </ul>
      <input placeholder="Missing someone? Add names, comma separated" value={extra} onChange={(e) => setExtra(e.target.value)} />
      {picked.length > max && <p className="small muted">Only the first {max} will be profiled at this depth.</p>}
      {error && <p className="error small">{error}</p>}
      <div className="row">
        <button onClick={approve} disabled={busy || (picked.length === 0 && !extra.trim())}>
          {busy ? "Starting..." : `Profile ${Math.min(picked.length + extra.split(",").filter((s) => s.trim()).length, max)} competitors`}
        </button>
      </div>
    </section>
  );
}

export default function RunPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const [run, setRun] = useState<Run | null>(null);
  const [events, setEvents] = useState<RunEvent[]>([]);
  const [report, setReport] = useState<ReportOut | null>(null);
  const [error, setError] = useState("");
  const lastEvent = useRef(0);

  const refresh = useCallback(async () => {
    try {
      const r = await api<Run>(`/runs/${id}`);
      setRun(r);
      const evs = await api<RunEvent[]>(`/runs/${id}/events?after=${lastEvent.current}`);
      if (evs.length) {
        lastEvent.current = evs[evs.length - 1].id;
        setEvents((prev) => [...prev, ...evs]);
      }
      if (r.status === "done" && !report) setReport(await api<ReportOut>(`/runs/${id}/report`));
      return r;
    } catch (e: any) {
      setError(e.message);
      return null;
    }
  }, [id, report]);

  useEffect(() => {
    let stop = false;
    let timer: ReturnType<typeof setTimeout>;
    const tick = async () => {
      const r = await refresh();
      if (!stop && (!r || !FINISHED.has(r.status))) timer = setTimeout(tick, 2500);
    };
    tick();
    return () => {
      stop = true;
      clearTimeout(timer);
    };
  }, [refresh]);

  if (error && !run) return <p className="error">{error}</p>;
  if (!run) return <p className="muted">Loading...</p>;

  const pct = Math.min(100, ((run.tokens_used ?? 0) / Math.max(run.token_budget || 1, 1)) * 100);
  const active = !FINISHED.has(run.status) && run.status !== "awaiting_approval";

  return (
    <main className="stack">
      <section>
        <h1>{run.brief.industry}</h1>
        <p className="muted">
          {[run.brief.segment, run.brief.region, run.depth].filter(Boolean).join(" · ")}
        </p>
      </section>

      {run.status !== "done" && (
        <section className="card stack">
          <div className="row" style={{ justifyContent: "space-between" }}>
            <h2 style={{ margin: 0 }}>
              {run.status === "awaiting_approval" ? "Waiting for your review" : run.status === "failed" ? "Something went wrong" : run.status === "cancelled" ? "Cancelled" : "Researching..."}
            </h2>
            {active && (
              <button className="ghost" onClick={() => api(`/runs/${run.id}/cancel`, { method: "POST" }).then(refresh)}>
                Cancel
              </button>
            )}
          </div>
          {run.error && <p className="error small">{run.error}</p>}
          <div className="grid2">
            {Object.entries(run.progress).map(([mod, p]) => (
              <div key={mod} className="card" style={{ padding: 14 }}>
                <div className="row" style={{ justifyContent: "space-between" }}>
                  <strong>{MODULE_LABEL[mod] ?? mod}</strong>
                  <span className={`badge ${p.status === "done" ? "good" : p.status === "awaiting_approval" ? "warn" : ""}`}>{p.status.replace("_", " ")}</span>
                </div>
                <div className="muted small">{p.last ?? "Waiting to start"}</div>
                {p.findings > 0 && <div className="small">{p.findings} findings so far</div>}
              </div>
            ))}
          </div>
          <div>
            <div className="row small" style={{ justifyContent: "space-between" }}>
              <span>{tokens(run.tokens_used ?? 0)} free-tier tokens used</span>
              <span className="muted">limit {tokens(run.token_budget || 0)}</span>
            </div>
            <div className="meter"><span style={{ width: `${pct}%` }} /></div>
          </div>
          <div className="events">
            <ul>{[...events].reverse().slice(0, 40).map((e) => <li key={e.id}><span className="muted">{new Date(e.ts).toLocaleTimeString()}</span> {e.message}</li>)}</ul>
          </div>
        </section>
      )}

      {run.status === "awaiting_approval" && <Checkpoint run={run} onDone={refresh} />}

      {report && (
        <>
          <p className="muted small no-print">
            {report.findings.length} findings · {tokens(run.tokens_used ?? 0)} free-tier tokens · cost $0
            {run.budget_stopped && " · research stopped early at the token limit"}
          </p>
          <Report data={report} />
        </>
      )}
    </main>
  );
}
