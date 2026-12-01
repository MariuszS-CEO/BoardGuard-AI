import { type ReactNode, useCallback, useEffect, useState } from "react";
import { api, type Citation, type Kpi, type Recommendation, type Section, type Series } from "./api";

export function useApi<T>(path: string | null) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(() => {
    if (!path) return;
    setError(null);
    api.get<T>(path).then(setData, (e: Error) => setError(e.message));
  }, [path]);
  useEffect(load, [load]);
  return { data, error, reload: load };
}

export function PageHeader({ eyebrow, title, children }: { eyebrow?: string; title: string; children?: ReactNode }) {
  return (
    <header className="page-header">
      <div>
        {eyebrow && <div className="eyebrow">{eyebrow}</div>}
        <h1>{title}</h1>
      </div>
      {children && <div className="page-actions">{children}</div>}
    </header>
  );
}

export const Loading = ({ error }: { error?: string | null }) =>
  error ? <div className="alert error">{error}</div> : <div className="loading"><span className="spinner" />Loading…</div>;

export function KpiTiles({ items }: { items: Kpi[] }) {
  return (
    <div className="kpis" style={{ gridTemplateColumns: `repeat(${Math.max(items.length, 1)}, minmax(0, 1fr))` }}>
      {items.map((k) => (
        <div key={k.label} className={`kpi tone-${k.tone}`}>
          <div className="kpi-label">{k.label}</div>
          <div className="kpi-value">{k.value}</div>
          <div className="kpi-caption">{k.caption}</div>
        </div>
      ))}
    </div>
  );
}

export function Citations({ items, linkable }: { items: Citation[]; linkable?: boolean }) {
  if (!items.length) return null;
  const target = (c: Citation) => {
    const kind = c.kind === "metric" ? "metrics" : c.kind === "finding" ? "findings" : `${c.kind}s`;
    return `#/evidence/${kind}?ref=${encodeURIComponent(c.ref)}`;
  };
  return (
    <div className="citations">
      {items.map((c) =>
        linkable ? (
          <a key={c.ref} className="cite" href={target(c)} title={c.label}>{c.ref}</a>
        ) : (
          <span key={c.ref} className="cite" title={c.label}>{c.ref}</span>
        ),
      )}
    </div>
  );
}

const PALETTE = ["#4f46e5", "#14b8a6", "#f59e0b", "#64748b"];

function niceStep(raw: number) {
  const exp = 10 ** Math.floor(Math.log10(raw || 1));
  const f = raw / exp;
  return (f <= 1 ? 1 : f <= 2 ? 2 : f <= 2.5 ? 2.5 : f <= 5 ? 5 : 10) * exp;
}

// Same rules as the PowerPoint/PDF renderers: lines zoom to the data, bars start at zero.
function scale(values: number[], tight: boolean) {
  const max = Math.max(...values, 1), min = Math.min(...values);
  const span = Math.max(max - min, max * 0.05, 0.1);
  const loRaw = tight ? min - span * 0.6 : 0;
  const hiRaw = tight ? max + span * 0.25 : max * 1.15;
  const step = niceStep((hiRaw - loRaw) / 4);
  return { lo: Math.max(0, Math.floor(loRaw / step) * step), hi: Math.ceil(hiRaw / step) * step, step };
}

export function Chart({ type, categories, series, height = 240 }: {
  type: "line" | "bar"; categories: string[]; series: Series[]; height?: number;
}) {
  const W = 760, H = height, padL = 40, padB = 28, padT = 24, padR = 12;
  const all = series.flatMap((s) => s.values);
  const { lo, hi, step: tick } = scale(all, type === "line");
  const plotW = W - padL - padR, plotH = H - padT - padB;
  const y = (v: number) => padT + plotH - ((v - lo) / (hi - lo || 1)) * plotH;
  const step = plotW / Math.max(categories.length, 1);
  const ticks = Array.from({ length: Math.round((hi - lo) / tick) + 1 }, (_, i) => lo + i * tick);
  const decimals = all.some((v) => !Number.isInteger(v)) ? 1 : 0;
  const fmt = (v: number) => v.toFixed(decimals);
  return (
    <svg className="chart" viewBox={`0 0 ${W} ${H}`} role="img" aria-label={series.map((s) => s.name).join(", ")}>
      {ticks.map((t) => (
        <g key={t}>
          <line x1={padL} x2={W - padR} y1={y(t)} y2={y(t)} className="grid" />
          <text x={padL - 6} y={y(t) + 4} className="axis" textAnchor="end">{Number.isInteger(tick) ? t.toFixed(0) : t.toFixed(1)}</text>
        </g>
      ))}
      {categories.map((c, i) => (
        <text key={c} x={padL + step * i + step / 2} y={H - 8} className="axis" textAnchor="middle">
          {c.length > 16 ? `${c.slice(0, 15)}…` : c}
        </text>
      ))}
      {type === "line"
        ? series.map((s, si) => {
            const pts = s.values.map((v, i) => [padL + step * i + step / 2, y(v)] as const);
            return (
              <g key={s.name}>
                <path d={`M${pts.map((p) => p.join(",")).join("L")}`} fill="none" stroke={PALETTE[si % 4]} strokeWidth={3} />
                {pts.map(([px, py], i) => (
                  <g key={i}>
                    <circle cx={px} cy={py} r={4.5} fill="#fff" stroke={PALETTE[si % 4]} strokeWidth={2.5} />
                    <text x={px} y={py - 10} className="value" textAnchor="middle">{fmt(s.values[i])}</text>
                  </g>
                ))}
              </g>
            );
          })
        : categories.map((_, i) => {
            const bw = Math.min(46, (step * 0.7) / series.length);
            const x0 = padL + step * i + (step - bw * series.length) / 2;
            return series.map((s, si) => (
              <g key={`${i}-${si}`}>
                <rect x={x0 + si * bw} y={y(s.values[i])} width={bw - 3} height={Math.max(0, y(lo) - y(s.values[i]))} rx={3} fill={PALETTE[si % 4]} />
                <text x={x0 + si * bw + (bw - 3) / 2} y={y(s.values[i]) - 5} className="value" textAnchor="middle">{fmt(s.values[i])}</text>
              </g>
            ));
          })}
      {series.length > 1 && (
        <g>
          {series.map((s, si) => (
            <g key={s.name} transform={`translate(${padL + si * 170}, 6)`}>
              <rect width={10} height={10} rx={2} fill={PALETTE[si % 4]} />
              <text x={16} y={9} className="axis">{s.name}</text>
            </g>
          ))}
        </g>
      )}
    </svg>
  );
}

export function DataTable({ columns, rows }: { columns: string[]; rows: (string | number | ReactNode)[][] }) {
  const tone = (v: unknown) =>
    typeof v === "string" && (v === "Above" || v === "Not ready" || v === "Yes" || /overdue/i.test(v)) ? "bad"
      : typeof v === "string" && ["Audit ready", "On target", "Within", "Improved"].includes(v) ? "good" : "";
  return (
    <div className="table-wrap">
      <table>
        <thead><tr>{columns.map((c) => <th key={c}>{c}</th>)}</tr></thead>
        <tbody>
          {rows.length === 0 && <tr><td colSpan={columns.length} className="muted">No records for this period.</td></tr>}
          {rows.map((r, i) => (
            <tr key={i}>{r.map((v, j) => <td key={j} className={tone(v)}>{v}</td>)}</tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function Recs({ items, linkable }: { items: Recommendation[]; linkable?: boolean }) {
  return (
    <div className="recs">
      {items.map((r) => (
        <div key={r.title} className="rec">
          <span className={`prio prio-${r.priority}`}>{r.priority}</span>
          <div className="rec-body">
            <strong>{r.title}</strong>
            <p>{r.rationale}</p>
            <Citations items={r.citations} linkable={linkable} />
          </div>
          <div className="rec-meta"><strong>{r.owner}</strong><span>{r.horizon}</span></div>
        </div>
      ))}
    </div>
  );
}

export function SectionView({ section: s, index, linkable }: { section: Section; index: number; linkable?: boolean }) {
  return (
    <section className="slide">
      <div className="slide-head">
        <span className="slide-no">{String(index + 2).padStart(2, "0")}</span>
        <div>
          <h3>{s.heading}</h3>
          {s.subheading && <p className="muted">{s.subheading}</p>}
        </div>
      </div>
      {s.kind === "kpis" && <KpiTiles items={s.kpis} />}
      {(s.kind === "narrative" || s.kind === "bullets" || (s.kind === "table" && s.statements.length > 0)) && (
        <ul className={s.kind === "narrative" ? "narrative" : "bullets"}>
          {s.statements.map((st, i) => (
            <li key={i}>
              <span>{st.text}</span>
              <Citations items={st.citations} linkable={linkable} />
            </li>
          ))}
        </ul>
      )}
      {s.kind === "table" && <DataTable columns={s.columns} rows={s.rows} />}
      {s.kind === "chart" && s.chart_type && <Chart type={s.chart_type} categories={s.categories} series={s.series} />}
      {s.kind === "recommendations" && <Recs items={s.recommendations} linkable={linkable} />}
    </section>
  );
}

export const Badge = ({ children, tone = "neutral" }: { children: ReactNode; tone?: string }) => (
  <span className={`badge badge-${tone}`}>{children}</span>
);

export const engineLabel = (engine: string) =>
  engine === "local-rules-v1" ? "Local narrative engine" : engine.replace(/^langchain:/, "LLM via LangChain · ");
