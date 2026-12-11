"use client";

import ReactMarkdown from "react-markdown";
import { useMemo, useState } from "react";
import type { Finding, MatrixRow, ReportOut } from "@/lib/api";

const CONF: Record<string, { cls: string; text: string }> = {
  high: { cls: "good", text: "Confirmed" },
  medium: { cls: "", text: "One source" },
  low: { cls: "warn", text: "Weak or disputed" },
};

const FALLBACK_TIP =
  "Written by a fallback model (Gemini, not open-weight) when the open models were busy. Check it against the source.";

function FallbackBadge() {
  return <span className="badge warn" title={FALLBACK_TIP}>Fallback model</span>;
}

function Citation({ refId, finding }: { refId: string; finding?: Finding }) {
  if (!finding) return <span className="cite muted">[{refId}]</span>;
  const src = finding.sources[0];
  return (
    <span className="cite" tabIndex={0}>
      <a href={src?.url} target="_blank" rel="noreferrer">[{refId.replace("F", "")}{finding.fallback_model ? "*" : ""}]</a>
      <span className="tip">
        <span className={`badge ${CONF[finding.confidence]?.cls}`}>{CONF[finding.confidence]?.text}</span>
        {finding.fallback_model && <> <FallbackBadge /></>}
        <div style={{ marginTop: 6 }}>{finding.claim}</div>
        {src?.quote && <div className="muted" style={{ marginTop: 6 }}>"{src.quote}"</div>}
        {src && (
          <div style={{ marginTop: 6, wordBreak: "break-all" }}>
            <a href={src.url} target="_blank" rel="noreferrer">{src.title || src.url}</a>
            {src.fetched_at && <span className="muted"> · read {src.fetched_at}</span>}
          </div>
        )}
      </span>
    </span>
  );
}

function CitedMarkdown({ text, byRef }: { text: string; byRef: Record<string, Finding> }) {
  // Turn [F12] into links the renderer swaps for hoverable citations.
  const linked = text.replace(/\[(F\d+)\]/g, "[$1](#cite-$1)");
  return (
    <div className="prose">
      <ReactMarkdown
        components={{
          a: ({ href, children }) => {
            const m = href?.match(/^#cite-(F\d+)$/);
            if (m) return <Citation refId={m[1]} finding={byRef[m[1]]} />;
            return <a href={href} target="_blank" rel="noreferrer">{children}</a>;
          },
        }}
      >
        {linked || "_Nothing to show for this module._"}
      </ReactMarkdown>
    </div>
  );
}

const COLUMN_ORDER = ["star_product", "valuation", "hq", "pricing", "positioning", "icp", "gtm", "strengths", "weaknesses"];
const LABEL: Record<string, string> = {
  star_product: "Star product",
  valuation: "Valuation / funding",
  hq: "HQ",
  icp: "Customers",
  gtm: "Go-to-market",
};

function matrixColumns(rows: MatrixRow[]): string[] {
  const present = new Set(rows.flatMap((r) => Object.keys(r)));
  return COLUMN_ORDER.filter((c) => present.has(c));
}

function Matrix({ rows, byRef }: { rows: MatrixRow[]; byRef: Record<string, Finding> }) {
  if (!rows?.length) return null;
  const cols = matrixColumns(rows);
  return (
    <div className="table-wrap" style={{ marginTop: 16 }}>
      <table>
        <thead>
          <tr>
            <th>Competitor</th>
            {cols.map((c) => <th key={c}>{LABEL[c] ?? c[0].toUpperCase() + c.slice(1)}</th>)}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.competitor}>
              <td>
                <strong>{r.competitor}</strong>
                <div className="muted small">{r.kind}</div>
                {r.fallback_model && <FallbackBadge />}
                {r.citations.map((c) => <Citation key={c} refId={c} finding={byRef[c]} />)}
              </td>
              {cols.map((c) => <td key={c}>{String(r[c] ?? "")}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function toCsv(rows: MatrixRow[]): string {
  const cols = ["competitor", "kind", ...matrixColumns(rows)];
  const esc = (v: unknown) => `"${String(v ?? "").replace(/"/g, '""')}"`;
  return [cols.join(","), ...rows.map((r) => cols.map((c) => esc(r[c])).join(","))].join("\n");
}

export default function Report({ data }: { data: ReportOut }) {
  const byModule = Object.fromEntries(data.reports.map((r) => [r.module, r]));
  const refs: Record<string, string> = byModule.summary?.data?.refs ?? {};
  const byId = useMemo(() => Object.fromEntries(data.findings.map((f) => [f.id, f])), [data.findings]);
  const byRef = useMemo(
    () => Object.fromEntries(Object.entries(refs).map(([ref, id]) => [ref, byId[id]]).filter(([, f]) => f)),
    [refs, byId],
  ) as Record<string, Finding>;
  const tabs = [
    { id: "summary", label: "Summary" },
    ...(byModule.market_research ? [{ id: "market_research", label: "Market research" }] : []),
    ...(byModule.competitors ? [{ id: "competitors", label: "Competitors" }] : []),
    { id: "sources", label: `Evidence (${data.findings.length})` },
  ];
  const [tab, setTab] = useState("summary");
  const current = byModule[tab];
  const matrix: MatrixRow[] = byModule.competitors?.data?.matrix ?? [];

  return (
    <section className="card">
      <h2>{byModule.summary?.title ?? data.run.brief.industry}</h2>
      <div className="tabs" role="tablist">
        {tabs.map((t) => (
          <button key={t.id} className="tab" role="tab" aria-selected={tab === t.id} onClick={() => setTab(t.id)}>
            {t.label}
          </button>
        ))}
      </div>
      {tab === "sources" ? (
        <div className="table-wrap">
          <table>
            <thead><tr><th>Claim</th><th>Type</th><th>Confidence</th><th>Source</th></tr></thead>
            <tbody>
              {data.findings.map((f) => (
                <tr key={f.id}>
                  <td>{f.claim}{f.entity && <div className="muted small">{f.entity}</div>}</td>
                  <td className="muted">{f.type}{f.date_of_fact && ` · ${f.date_of_fact}`}</td>
                  <td>
                    <span className={`badge ${CONF[f.confidence]?.cls}`}>{CONF[f.confidence]?.text}</span>
                    {f.fallback_model && <div style={{ marginTop: 4 }}><FallbackBadge /></div>}
                  </td>
                  <td style={{ wordBreak: "break-all" }}>
                    {f.sources.map((s) => (
                      <div key={s.url}><a href={s.url} target="_blank" rel="noreferrer">{s.title || s.url}</a></div>
                    ))}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <>
          <CitedMarkdown text={current?.markdown ?? ""} byRef={byRef} />
          {tab === "summary" && byModule.summary?.data?.open_questions?.length > 0 && (
            <div style={{ marginTop: 16 }}>
              <h3>Worth asking next</h3>
              <ul>{byModule.summary.data.open_questions.map((q: string) => <li key={q}>{q}</li>)}</ul>
            </div>
          )}
          {tab === "competitors" && (
            <>
              <Matrix rows={matrix} byRef={byRef} />
              {matrix.length > 0 && (
                <a
                  className="btn ghost"
                  style={{ marginTop: 12 }}
                  download="competitor-matrix.csv"
                  href={`data:text/csv;charset=utf-8,${encodeURIComponent(toCsv(matrix))}`}
                >
                  Download matrix (CSV)
                </a>
              )}
            </>
          )}
        </>
      )}
      <p className="muted small" style={{ marginTop: 16 }}>
        Hover a number to see the claim and its source. A * marks a finding from the fallback model. Use your browser's Print to save as PDF.
      </p>
    </section>
  );
}
