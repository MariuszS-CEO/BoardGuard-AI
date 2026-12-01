// Typed client for the BoardGuard AI API. The bearer token lives in sessionStorage so it is dropped
// when the tab closes. Downloads use fetch + Blob so the token never appears in a URL.

const TOKEN_KEY = "bg.token";

export type Role = "admin" | "security_lead" | "analyst" | "executive" | "board_member";
export type Tone = "good" | "bad" | "neutral";
export interface User { id: string; email: string; display_name: string; title: string; role: Role; is_active: boolean }
export interface Me { user: User; tenant_name: string; tenant_slug: string; is_sample: boolean; permissions: string[] }

export interface Citation { ref: string; kind: string; label: string }
export interface Statement { text: string; citations: Citation[] }
export interface Kpi { label: string; value: string; caption: string; tone: Tone }
export interface Series { name: string; values: number[] }
export interface Recommendation {
  priority: "P1" | "P2" | "P3"; title: string; rationale: string; owner: string; horizon: string; citations: Citation[];
}
export interface Section {
  kind: "kpis" | "narrative" | "bullets" | "table" | "chart" | "recommendations";
  heading: string; subheading: string; kpis: Kpi[]; statements: Statement[]; columns: string[]; rows: string[][];
  chart_type: "line" | "bar" | null; categories: string[]; series: Series[]; unit: string; recommendations: Recommendation[];
}
export interface ReportDocument {
  report_type: string; title: string; subtitle: string; tenant_name: string; is_sample: boolean; period: string;
  period_label: string; audience: string; generated_at: string; as_of: string; narrative_engine: string;
  headline: Statement; sections: Section[]; disclaimer: string;
}
export interface ReportType { key: string; title: string; description: string; audience: string }
export interface ReportSummary {
  id: string; report_type: string; title: string; period: string; narrative_engine: string; created_at: string;
  created_by_name: string | null;
}
export interface Report extends ReportSummary { document: ReportDocument }
export interface Summary {
  tenant_name: string; is_sample: boolean; period: string; period_label: string; headline: Statement;
  narrative: Statement[]; kpis: Kpi[]; trend: { period: string; label: string; score: number; risk_exposure: number }[];
  dimensions: Record<string, number>; audit_status: string;
  top_risks: { ref: string; title: string; score: number; prior: number; above_appetite: boolean }[];
  top_vendors: { ref: string; name: string; service: string; score: number }[];
  narrative_engine: string; llm_configured: boolean;
}
export interface Answer {
  question: string; intent: string; answer: string; bullets: string[]; citations: Citation[];
  table: { columns: string[]; rows: string[][] } | null; engine: string; follow_ups: string[];
}
export interface AuditEvent { id: string; action: string; entity: string; entity_id: string | null; detail: Record<string, unknown>; created_at: string }

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

export const session = {
  get: () => sessionStorage.getItem(TOKEN_KEY),
  set: (t: string) => sessionStorage.setItem(TOKEN_KEY, t),
  clear: () => sessionStorage.removeItem(TOKEN_KEY),
};

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  const token = session.get();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  if (init.body) headers.set("Content-Type", "application/json");
  const res = await fetch(path, { ...init, headers });
  if (res.status === 401) session.clear();
  if (!res.ok) {
    let detail = res.statusText;
    try { detail = (await res.json()).detail ?? detail; } catch { /* non-JSON error body */ }
    throw new ApiError(res.status, typeof detail === "string" ? detail : JSON.stringify(detail));
  }
  return (res.status === 204 ? undefined : await res.json()) as T;
}

export const api = {
  login: (tenant: string, email: string, password: string) =>
    request<{ access_token: string }>("/api/v1/auth/login", { method: "POST", body: JSON.stringify({ tenant, email, password }) }),
  logout: () => request<void>("/api/v1/auth/logout", { method: "POST" }),
  me: () => request<Me>("/api/v1/auth/me"),
  get: <T>(path: string) => request<T>(`/api/v1${path}`),
  post: <T>(path: string, body: unknown) => request<T>(`/api/v1${path}`, { method: "POST", body: JSON.stringify(body) }),
  patch: <T>(path: string, body: unknown) => request<T>(`/api/v1${path}`, { method: "PATCH", body: JSON.stringify(body) }),
  async download(path: string, fallbackName: string) {
    const res = await fetch(`/api/v1${path}`, { headers: { Authorization: `Bearer ${session.get() ?? ""}` } });
    if (!res.ok) throw new ApiError(res.status, res.statusText);
    const match = /filename="([^"]+)"/.exec(res.headers.get("Content-Disposition") ?? "");
    const url = URL.createObjectURL(await res.blob());
    const a = document.createElement("a");
    a.href = url; a.download = match?.[1] ?? fallbackName; a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  },
};

export const can = (me: Me, permission: string) => me.permissions.includes(permission);
export const go = (path: string) => { window.location.hash = `#/${path}`; };
