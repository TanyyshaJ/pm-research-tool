"use client";

import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { useEffect, useMemo, useState } from "react";
import { download, type Finding, type MatrixRow, type ReportOut } from "@/lib/api";

const CONF: Record<string, { cls: string; text: string }> = {
  high: { cls: "good", text: "Confirmed" },
  medium: { cls: "", text: "One source" },
  low: { cls: "warn", text: "Weak or disputed" },
};

const FALLBACK_TIP =
  "Written by a fallback model (Gemini, not open-weight) when the open models were busy. Check it against the source.";

const TAB_ORDER: { id: string; label: string }[] = [
  { id: "summary", label: "Summary" },
  { id: "market_research", label: "Market" },
  { id: "competitors", label: "Competitors" },
  { id: "features", label: "Features" },
  { id: "customers", label: "Customers" },
  { id: "pricing", label: "Pricing" },
  { id: "news", label: "News" },
  { id: "opportunities", label: "Opportunities" },
  { id: "fit_check", label: "Your product" },
];

type ByRef = Record<string, Finding>;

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

function Cites({ refs, byRef }: { refs?: string[]; byRef: ByRef }) {
  return <>{(refs ?? []).map((r) => <Citation key={r} refId={r} finding={byRef[r]} />)}</>;
}

function CitedMarkdown({ text, byRef }: { text: string; byRef: ByRef }) {
  // Turn [F12] into links the renderer swaps for hoverable citations.
  // Models sometimes cite in prose as "(F13, F23)"; treat that like [F13][F23].
  const bracketed = text.replace(/\(\s*(F\d+(?:\s*[,;]\s*F\d+)*)\s*\)/g, (_, refs: string) =>
    refs.split(/[,;]/).map((r) => `[${r.trim()}]`).join(""),
  );
  const linked = bracketed.replace(/\[(F\d+)\]/g, "[$1](#cite-$1)");
  return (
    <div className="prose">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{
          a: ({ href, children }) => {
            const m = href?.match(/^#cite-(F\d+)$/);
            if (m) return <Citation refId={m[1]} finding={byRef[m[1]]} />;
            return <a href={href} target="_blank" rel="noreferrer">{children}</a>;
          },
        }}
      >
        {linked || "_Nothing to show for this tab._"}
      </ReactMarkdown>
    </div>
  );
}

// ---- sortable table helper -------------------------------------------------------------
function useSort<T>(rows: T[], initial?: keyof T) {
  const [key, setKey] = useState<keyof T | undefined>(initial);
  const [asc, setAsc] = useState(true);
  const sorted = useMemo(() => {
    if (!key) return rows;
    const val = (r: T) => {
      const v = r[key] as unknown;
      return typeof v === "number" ? v : String(v ?? "").toLowerCase().replace(/^unknown$/, "￿");
    };
    return [...rows].sort((a, b) => (val(a) < val(b) ? -1 : val(a) > val(b) ? 1 : 0) * (asc ? 1 : -1));
  }, [rows, key, asc]);
  const header = (k: keyof T, label: string) => (
    <th
      key={String(k)}
      className="sortable"
      onClick={() => (k === key ? setAsc(!asc) : (setKey(k), setAsc(true)))}
      aria-sort={k === key ? (asc ? "ascending" : "descending") : "none"}
    >
      {label} {k === key ? (asc ? "▲" : "▼") : ""}
    </th>
  );
  return { sorted, header };
}

// ---- Competitors -------------------------------------------------------------------------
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

function CompetitorMatrix({ rows, byRef }: { rows: MatrixRow[]; byRef: ByRef }) {
  const cols = matrixColumns(rows);
  const { sorted, header } = useSort(rows as any[]);
  if (!rows?.length) return null;
  return (
    <div className="table-wrap" style={{ marginTop: 16 }}>
      <table>
        <thead>
          <tr>
            {header("competitor", "Competitor")}
            {header("kind", "Type")}
            {cols.map((c) => header(c, LABEL[c] ?? c[0].toUpperCase() + c.slice(1)))}
          </tr>
        </thead>
        <tbody>
          {sorted.map((r: MatrixRow) => (
            <tr key={r.competitor}>
              <td>
                <strong>{r.competitor}</strong> {r.fallback_model && <FallbackBadge />}
                <Cites refs={r.citations} byRef={byRef} />
              </td>
              <td className="muted">{r.kind}</td>
              {cols.map((c) => <td key={c}>{String(r[c] ?? "")}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function toCsv(rows: Record<string, unknown>[], cols: string[]): string {
  const esc = (v: unknown) => `"${String(Array.isArray(v) ? v.join("; ") : v ?? "").replace(/"/g, '""')}"`;
  return [cols.join(","), ...rows.map((r) => cols.map((c) => esc(r[c])).join(","))].join("\n");
}

function CsvLink({ name, csv }: { name: string; csv: string }) {
  return (
    <a className="btn ghost no-print" style={{ marginTop: 12 }} download={name} href={`data:text/csv;charset=utf-8,${encodeURIComponent(csv)}`}>
      Download table (CSV)
    </a>
  );
}

// ---- Features ------------------------------------------------------------------------------
type FeatureMatrix = { competitors: string[]; rows: { feature: string; tag: string; coverage: number; cells: Record<string, string>; fallback_model?: boolean }[] };
const TAG_CLS: Record<string, string> = { "table stakes": "stakes", differentiator: "diff", emerging: "emerging", common: "" };

function FeatureTable({ matrix, byRef }: { matrix?: FeatureMatrix; byRef: ByRef }) {
  const [filter, setFilter] = useState("all");
  if (!matrix?.rows?.length) return <p className="muted">No feature evidence was found in this run.</p>;
  const tags = ["all", ...Array.from(new Set(matrix.rows.map((r) => r.tag)))];
  const rows = matrix.rows.filter((r) => filter === "all" || r.tag === filter);
  const csvRows = matrix.rows.map((r) => ({ feature: r.feature, tag: r.tag, ...Object.fromEntries(matrix.competitors.map((c) => [c, r.cells[c] ? "yes" : ""])) }));
  return (
    <div style={{ marginTop: 16 }}>
      <div className="chips no-print" style={{ marginBottom: 10 }}>
        {tags.map((t) => (
          <button key={t} type="button" className="chip" aria-pressed={filter === t} onClick={() => setFilter(t)}>
            {t === "all" ? `All (${matrix.rows.length})` : `${t} (${matrix.rows.filter((r) => r.tag === t).length})`}
          </button>
        ))}
      </div>
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Feature</th>
              <th>Tag</th>
              {matrix.competitors.map((c) => <th key={c} style={{ textAlign: "center" }}>{c}</th>)}
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.feature}>
                <td><strong>{r.feature}</strong> {r.fallback_model && <FallbackBadge />}</td>
                <td><span className={`tag ${TAG_CLS[r.tag] ?? ""}`}>{r.tag}</span></td>
                {matrix.competitors.map((c) =>
                  r.cells[c] ? (
                    <td key={c} className="yes">✓<Citation refId={r.cells[c]} finding={byRef[r.cells[c]]} /></td>
                  ) : (
                    <td key={c} className="no" title="Not found in the pages read (it may still exist)">·</td>
                  ),
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="muted small">A dot means the feature wasn't found on the pages read for that company, not that it is missing for sure.</p>
      <CsvLink name="feature-matrix.csv" csv={toCsv(csvRows, ["feature", "tag", ...matrix.competitors])} />
    </div>
  );
}

// ---- Pricing ---------------------------------------------------------------------------------
type PricingRow = { competitor: string; model: string; free_tier: string; plans: string[]; enterprise: string; citations: string[]; fallback_model?: boolean };

function PricingTable({ rows, byRef }: { rows?: PricingRow[]; byRef: ByRef }) {
  const { sorted, header } = useSort(rows ?? []);
  if (!rows?.length) return <p className="muted">No pricing pages could be read in this run.</p>;
  return (
    <div style={{ marginTop: 16 }}>
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              {header("competitor", "Competitor")}
              {header("model", "Pricing model")}
              {header("free_tier", "Free tier / trial")}
              <th>Plans and prices</th>
              <th>Enterprise</th>
            </tr>
          </thead>
          <tbody>
            {sorted.map((r) => (
              <tr key={r.competitor}>
                <td><strong>{r.competitor}</strong> {r.fallback_model && <FallbackBadge />}<Cites refs={r.citations} byRef={byRef} /></td>
                <td>{r.model}</td>
                <td>{r.free_tier}</td>
                <td>{r.plans.length ? <ul style={{ margin: 0, paddingLeft: 16 }}>{r.plans.map((p) => <li key={p}>{p}</li>)}</ul> : <span className="muted">not listed</span>}</td>
                <td>{r.enterprise}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <CsvLink name="pricing.csv" csv={toCsv(rows as any, ["competitor", "model", "free_tier", "plans", "enterprise"])} />
    </div>
  );
}

// ---- News ---------------------------------------------------------------------------------
type NewsRow = { date: string; type: string; entity: string; event: string; ref: string; fallback_model?: boolean };

function Timeline({ rows, byRef }: { rows?: NewsRow[]; byRef: ByRef }) {
  const [type, setType] = useState("all");
  if (!rows?.length) return <p className="muted">No dated events were found in this run.</p>;
  const types = ["all", ...Array.from(new Set(rows.map((r) => r.type)))];
  return (
    <>
      <div className="chips no-print" style={{ marginTop: 16 }}>
        {types.map((t) => (
          <button key={t} type="button" className="chip" aria-pressed={type === t} onClick={() => setType(t)}>{t}</button>
        ))}
      </div>
      <ul className="timeline">
        {rows.filter((r) => type === "all" || r.type === type).map((r) => (
          <li key={r.ref}>
            <div className="small muted">{r.date} · {r.type}{r.entity ? ` · ${r.entity}` : ""}</div>
            <div>{r.event}<Citation refId={r.ref} finding={byRef[r.ref]} /> {r.fallback_model && <FallbackBadge />}</div>
          </li>
        ))}
      </ul>
    </>
  );
}

// ---- Customers --------------------------------------------------------------------------------
type Voice = { type: string; entity: string; claim: string; quote: string; url: string; ref: string; fallback_model?: boolean };
const VOICE_LABEL: Record<string, string> = {
  pain: "Pains", complaint: "Complaints", switching_reason: "Why people switch", wish: "Wishes",
  job_to_be_done: "Jobs to be done", praise: "Praise",
};

function Voices({ rows, byRef }: { rows?: Voice[]; byRef: ByRef }) {
  if (!rows?.length) return <p className="muted">No customer voices were found in this run.</p>;
  const groups = Array.from(new Set(rows.map((r) => r.type)));
  return (
    <div className="grid2" style={{ marginTop: 16 }}>
      {groups.map((g) => (
        <div key={g} className="card" style={{ padding: 14 }}>
          <h3>{VOICE_LABEL[g] ?? g.replace(/_/g, " ")}</h3>
          {rows.filter((r) => r.type === g).map((r) => (
            <div key={r.ref} style={{ marginTop: 10 }}>
              <div>{r.claim}<Citation refId={r.ref} finding={byRef[r.ref]} /> {r.fallback_model && <FallbackBadge />}</div>
              {r.entity && <div className="small muted">about {r.entity}</div>}
              {r.quote && <div className="quote small">"{r.quote}"</div>}
            </div>
          ))}
        </div>
      ))}
    </div>
  );
}

// ---- Opportunities -----------------------------------------------------------------------------
type Opp = { title: string; type: string; description: string; why_now: string; risks: string; evidence: string[]; doc_refs: number; score: number; strength: string; fallback_model?: boolean };
const STRENGTH: Record<string, string> = { strong: "good", moderate: "", thin: "warn" };

function Opportunities({ items, byRef }: { items?: Opp[]; byRef: ByRef }) {
  if (!items?.length) return null;
  return (
    <div style={{ marginTop: 8 }}>
      <p className="muted small">Strength counts the findings behind each idea, how confident they are, and whether several agents agree.</p>
      {items.map((o, i) => (
        <div key={o.title} className="opp">
          <div className="row" style={{ justifyContent: "space-between" }}>
            <h3 style={{ margin: 0 }}>{i + 1}. {o.title}</h3>
            <span className={`badge ${STRENGTH[o.strength] ?? ""}`}>{o.strength} evidence</span>
          </div>
          <div className="small muted">{o.type.replace(/_/g, " ")} {o.fallback_model && <FallbackBadge />}</div>
          <CitedMarkdown text={o.description + (/\[F\d+\]/.test(o.description) ? "" : " " + o.evidence.map((r) => `[${r}]`).join(""))} byRef={byRef} />
          {o.doc_refs > 0 && <p className="small muted">Also backed by {o.doc_refs} passage(s) of your documents.</p>}
          <div className="small"><CitedMarkdown text={`**Why now:** ${o.why_now}`} byRef={byRef} /></div>
          <div className="small"><CitedMarkdown text={`**Risk:** ${o.risks}`} byRef={byRef} /></div>
        </div>
      ))}
    </div>
  );
}

// ---- Sources (Source Librarian) -----------------------------------------------------------------
function Sources({ findings, idToRef }: { findings: Finding[]; idToRef: Record<string, string> }) {
  const pages = useMemo(() => {
    const m = new Map<string, { url: string; title: string; claims: Finding[] }>();
    for (const f of findings) {
      for (const s of f.sources) {
        const p = m.get(s.url) ?? { url: s.url, title: s.title || s.url, claims: [] };
        p.claims.push(f);
        m.set(s.url, p);
      }
    }
    return [...m.values()].sort((a, b) => b.claims.length - a.claims.length);
  }, [findings]);
  return (
    <div className="table-wrap">
      <p className="muted small">{pages.length} pages back {findings.length} findings. Every claim in the report links to one of these.</p>
      <table>
        <thead><tr><th>Page</th><th>Claims it supports</th></tr></thead>
        <tbody>
          {pages.map((p) => (
            <tr key={p.url}>
              <td style={{ wordBreak: "break-all", width: "38%" }}>
                <a href={p.url} target="_blank" rel="noreferrer">{p.title}</a>
                <div className="muted small">{new URL(p.url).hostname}</div>
              </td>
              <td>
                {p.claims.map((f) => (
                  <div key={f.id} className="small" style={{ marginBottom: 4 }}>
                    <span className="muted">{idToRef[f.id]?.replace("F", "#") ?? ""} </span>
                    {f.claim} <span className={`badge ${CONF[f.confidence]?.cls}`}>{CONF[f.confidence]?.text}</span>{" "}
                    {f.fallback_model && <FallbackBadge />}
                  </div>
                ))}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

// ---- One tab --------------------------------------------------------------------------------
function TabBody({ id, data, byRef }: { id: string; data: ReportOut; byRef: ByRef }) {
  const rep = data.reports.find((r) => r.module === id);
  const d = rep?.data ?? {};
  const fallbackCount = data.findings.filter((f) => f.module === id && f.fallback_model).length;
  return (
    <>
      {fallbackCount > 0 && (
        <p className="small"><FallbackBadge /> {fallbackCount} finding{fallbackCount > 1 ? "s" : ""} in this tab came from the fallback model.</p>
      )}
      {id === "opportunities" && d.items?.length > 0 ? (
        rep?.markdown?.startsWith("> **Caution") && <CitedMarkdown text={rep.markdown.split("\n\n")[0]} byRef={byRef} />
      ) : (
        <CitedMarkdown text={rep?.markdown ?? ""} byRef={byRef} />
      )}
      {id === "summary" && d.open_questions?.length > 0 && (
        <div style={{ marginTop: 16 }}>
          <h3>Worth asking next</h3>
          <ul>{d.open_questions.map((q: string) => <li key={q}>{q}</li>)}</ul>
        </div>
      )}
      {id === "competitors" && d.matrix?.length > 0 && (
        <>
          <CompetitorMatrix rows={d.matrix} byRef={byRef} />
          <CsvLink name="competitor-matrix.csv" csv={toCsv(d.matrix, ["competitor", "kind", ...matrixColumns(d.matrix)])} />
        </>
      )}
      {id === "features" && <FeatureTable matrix={d.matrix} byRef={byRef} />}
      {id === "pricing" && <PricingTable rows={d.table} byRef={byRef} />}
      {id === "news" && <Timeline rows={d.timeline} byRef={byRef} />}
      {id === "customers" && <Voices rows={d.voices} byRef={byRef} />}
      {id === "opportunities" && <Opportunities items={d.items} byRef={byRef} />}
    </>
  );
}

export default function Report({ data }: { data: ReportOut }) {
  const byModule = Object.fromEntries(data.reports.map((r) => [r.module, r]));
  const refs: Record<string, string> = byModule.summary?.data?.refs ?? {};
  const byId = useMemo(() => Object.fromEntries(data.findings.map((f) => [f.id, f])), [data.findings]);
  const idToRef = useMemo(() => Object.fromEntries(Object.entries(refs).map(([ref, id]) => [id, ref])), [refs]);
  const byRef = useMemo(
    () => Object.fromEntries(Object.entries(refs).map(([ref, id]) => [ref, byId[id]]).filter(([, f]) => f)),
    [refs, byId],
  ) as ByRef;
  const tabs = [
    ...TAB_ORDER.filter((t) => t.id === "summary" || byModule[t.id]),
    { id: "sources", label: `Sources (${data.findings.length})` },
  ];
  const [tab, setTab] = useState("summary");
  const [printing, setPrinting] = useState(false);
  const [exportError, setExportError] = useState("");

  useEffect(() => {
    if (!printing) return;
    const done = () => setPrinting(false);
    window.addEventListener("afterprint", done);
    const t = setTimeout(() => window.print(), 300); // let every tab render first
    return () => {
      clearTimeout(t);
      window.removeEventListener("afterprint", done);
    };
  }, [printing]);

  return (
    <section className="card">
      <div className="row" style={{ justifyContent: "space-between", alignItems: "flex-start" }}>
        <h2>{byModule.summary?.title ?? data.run.brief.industry}</h2>
        <div className="row no-print">
          <button
            className="ghost"
            onClick={() =>
              download(`/runs/${data.run.id}/export.md`, "report.md").catch((e) => setExportError(e.message))
            }
          >
            Markdown
          </button>
          <button className="ghost" onClick={() => setPrinting(true)}>PDF</button>
        </div>
      </div>
      {exportError && <p className="error small">{exportError}</p>}
      {printing ? (
        TAB_ORDER.filter((t) => t.id === "summary" || byModule[t.id]).map((t) => (
          <div key={t.id} className="print-section">
            <h2>{byModule[t.id]?.title && t.id !== "summary" ? byModule[t.id].title : t.label}</h2>
            <TabBody id={t.id} data={data} byRef={byRef} />
          </div>
        ))
      ) : (
        <>
          <div className="tabs" role="tablist">
            {tabs.map((t) => (
              <button key={t.id} className="tab" role="tab" aria-selected={tab === t.id} onClick={() => setTab(t.id)}>
                {t.label}
              </button>
            ))}
          </div>
          {tab === "sources" ? <Sources findings={data.findings} idToRef={idToRef} /> : <TabBody id={tab} data={data} byRef={byRef} />}
        </>
      )}
      <p className="muted small no-print" style={{ marginTop: 16 }}>
        Hover a number to see the claim, its quote and its source. A * marks a finding from the fallback model. PDF opens your
        browser's print dialog with every tab; choose "Save as PDF".
      </p>
    </section>
  );
}
