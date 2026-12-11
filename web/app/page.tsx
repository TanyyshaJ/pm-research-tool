"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { api, getToken, tokens, type Run } from "@/lib/api";

const TEMPLATES = [
  { label: "Entering a new market", angle: "evaluating_entry", modules: "market_research,competitors" },
  { label: "Quarterly competitor review", angle: "competitive_review", modules: "competitors" },
  { label: "Board or investor prep", angle: "investor_prep", modules: "market_research,competitors" },
];

const STATUS: Record<string, string> = {
  queued: "Queued",
  running: "Researching",
  awaiting_approval: "Needs your review",
  synthesizing: "Writing report",
  done: "Ready",
  failed: "Failed",
  cancelled: "Cancelled",
};

export default function Home() {
  const router = useRouter();
  const [industry, setIndustry] = useState("");
  const [template, setTemplate] = useState<number | null>(null);
  const [runs, setRuns] = useState<Run[]>([]);

  useEffect(() => {
    if (!getToken()) {
      router.replace("/signup");
      return;
    }
    api<Run[]>("/runs").then(setRuns).catch(() => {});
  }, [router]);

  function start(e: React.FormEvent) {
    e.preventDefault();
    if (industry.trim().length < 2) return;
    const params = new URLSearchParams({ industry: industry.trim() });
    if (template !== null) {
      params.set("angle", TEMPLATES[template].angle);
      params.set("modules", TEMPLATES[template].modules);
    }
    router.push(`/new?${params}`);
  }

  return (
    <main className="stack">
      <section style={{ padding: "32px 0 8px" }}>
        <h1>What market are you researching?</h1>
        <p className="muted">Type an industry. You'll pick a focus, see the plan and cost, then get a sourced report.</p>
      </section>
      <form onSubmit={start} className="row" style={{ flexWrap: "nowrap" }}>
        <input
          className="search"
          autoFocus
          placeholder="e.g. Voice AI, test management platforms"
          value={industry}
          onChange={(e) => setIndustry(e.target.value)}
        />
        <button disabled={industry.trim().length < 2} style={{ padding: "14px 20px" }}>Start</button>
      </form>
      <div>
        <div className="label">Or start from a job</div>
        <div className="chips">
          {TEMPLATES.map((t, i) => (
            <button
              key={t.label}
              type="button"
              className="chip"
              aria-pressed={template === i}
              onClick={() => setTemplate(template === i ? null : i)}
            >
              {t.label}
            </button>
          ))}
        </div>
      </div>

      {runs.length > 0 && (
        <section className="card">
          <h2>Recent research</h2>
          <div className="table-wrap">
            <table>
              <thead>
                <tr><th>Industry</th><th>Depth</th><th>Status</th><th>Tokens</th><th>Started</th></tr>
              </thead>
              <tbody>
                {runs.map((r) => (
                  <tr key={r.id}>
                    <td>
                      <Link href={`/runs/${r.id}`}>{r.brief.industry}</Link>
                      {r.brief.segment && <div className="muted small">{r.brief.segment}</div>}
                    </td>
                    <td>{r.depth}</td>
                    <td>{STATUS[r.status] ?? r.status}</td>
                    <td>{tokens(r.tokens_used ?? 0)}</td>
                    <td className="muted">{new Date(r.created_at).toLocaleString()}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </main>
  );
}
