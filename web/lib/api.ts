"use client";

export type Usage = {
  plan: string;
  runs_today: number;
  daily_run_limit: number;
  runs_left_today: number;
  tokens_this_month: number;
};

export type Me = {
  user: { id: string; email: string; name: string };
  workspace: { id: string; name: string; plan: string; role: string };
  usage: Usage;
  live_model: boolean;
};

export type Options = {
  industry: string;
  summary: string;
  segments: string[];
  buyer_types: string[];
  use_cases: string[];
  notable_players: { name: string; description: string }[];
  angles: { id: string; label: string }[];
  customer_sizes: string[];
  regions: string[];
  depths: { id: string; label: string; hint: string }[];
};

export type Brief = {
  industry: string;
  segment: string;
  angle: string;
  customer: { size: string[]; model: string };
  region: string;
  horizon_months: number;
  depth: "quick" | "standard" | "deep";
  modules: ModuleId[];
  known_competitors: string[];
  notes: string;
  product_name: string;
  product_url: string;
  product_description: string;
  document_ids: string[];
};

export type ModuleId =
  | "market_research"
  | "competitors"
  | "features"
  | "customers"
  | "pricing"
  | "news"
  | "opportunities"
  | "fit_check";

export type UploadedDoc = { id: string; filename: string; kind: string; chars: number; created_at: string };

export type Plan = {
  modules: string[];
  added: string[];
  tasks: { id: string; module: string; kind: string; label: string }[];
  estimate_tokens: number;
  token_budget: number;
  minutes: string;
  checkpoint: boolean;
};

export type Candidate = { name: string; website?: string; kind?: string; why?: string; source_url?: string };

export type Run = {
  id: string;
  status: string;
  stage: string;
  depth: string;
  brief: Brief;
  plan: Plan;
  progress: Record<string, { status: string; findings: number; last?: string }>;
  competitor_candidates: Candidate[] | null;
  approved_competitors: string[] | null;
  token_budget: number;
  tokens_used: number;
  budget_stopped: boolean;
  error: string | null;
  created_at: string;
  finished_at: string | null;
};

export type RunEvent = { id: number; ts: string; kind: string; message: string };

export type Finding = {
  id: string;
  module: string;
  claim: string;
  type: string;
  entity: string;
  sources: { url: string; title?: string; quote?: string; fetched_at?: string }[];
  date_of_fact: string;
  confidence: "high" | "medium" | "low";
  fallback_model?: boolean;
};

// Columns vary: free-engine runs have star_product / valuation / hq / pricing / positioning;
// older sample reports have icp / gtm / strengths / weaknesses.
export type MatrixRow = {
  competitor: string;
  kind: string;
  citations: string[];
  fallback_model?: boolean;
  [column: string]: string | string[] | boolean | undefined;
};

export type ReportOut = {
  run: Run;
  reports: { module: string; title: string; markdown: string; data: Record<string, any> }[];
  findings: Finding[];
};

const TOKEN_KEY = "pmr_token";

export function getToken(): string | null {
  try {
    return localStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
}

export function setToken(token: string | null) {
  try {
    if (token) localStorage.setItem(TOKEN_KEY, token);
    else localStorage.removeItem(TOKEN_KEY);
  } catch {
    /* storage unavailable: session lasts for this page only */
  }
}

export class ApiError extends Error {
  constructor(public status: number, message: string, public detail?: any) {
    super(message);
  }
}

async function request(path: string, init: { method?: string; body?: unknown; form?: FormData } = {}): Promise<Response> {
  const token = getToken();
  const res = await fetch(`/api${path}`, {
    method: init.method ?? (init.body || init.form ? "POST" : "GET"),
    headers: {
      ...(init.form ? {} : { "Content-Type": "application/json" }),
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: init.form ?? (init.body ? JSON.stringify(init.body) : undefined),
  });
  if (!res.ok) {
    let detail: any = undefined;
    try {
      detail = (await res.json()).detail;
    } catch {
      /* not JSON */
    }
    const message =
      typeof detail === "string" ? detail : detail?.message ?? `Request failed (${res.status})`;
    if (res.status === 401 && typeof window !== "undefined" && !path.startsWith("/auth")) {
      setToken(null);
      window.location.href = "/login";
    }
    throw new ApiError(res.status, message, detail);
  }
  return res;
}

export async function api<T>(path: string, init: { method?: string; body?: unknown; form?: FormData } = {}): Promise<T> {
  const res = await request(path, init);
  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

export async function uploadDocument(file: File): Promise<UploadedDoc> {
  const form = new FormData();
  form.append("file", file);
  return api<UploadedDoc>("/documents", { form });
}

/** Download an authenticated file (the Markdown export) through the browser. */
export async function download(path: string, fallbackName: string) {
  const res = await request(path);
  const name = res.headers.get("content-disposition")?.match(/filename="([^"]+)"/)?.[1] ?? fallbackName;
  const url = URL.createObjectURL(await res.blob());
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export const tokens = (n: number) => (n >= 1000 ? `${Math.round(n / 1000)}K` : `${n}`);
