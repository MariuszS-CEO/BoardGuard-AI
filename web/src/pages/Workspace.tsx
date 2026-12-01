import { useState } from "react";
import { api, can, go, type Me, type Report, type ReportType, type Summary } from "../api";
import { Badge, Chart, Citations, KpiTiles, Loading, PageHeader, engineLabel, useApi } from "../components";

const ICONS: Record<string, string> = {
  board_report: "◆", executive_summary: "≡", quarterly_security_review: "◷", audit_status: "✓",
  due_diligence: "⌕", investor_report: "↗", strategic_recommendations: "➜",
};

export default function Workspace({ me }: { me: Me }) {
  const summary = useApi<Summary>("/summary");
  const types = useApi<ReportType[]>(can(me, "reports:view") ? "/report-types" : null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const linkable = can(me, "evidence:view");
  const s = summary.data;

  const generate = async (key: string) => {
    setBusy(key);
    setError(null);
    try {
      const report = await api.post<Report>("/reports", { report_type: key });
      go(`reports/${report.id}`);
    } catch (e) {
      setError((e as Error).message);
      setBusy(null);
    }
  };

  if (!s) return <Loading error={summary.error} />;
  return (
    <div className="page">
      <PageHeader eyebrow={`${s.period_label} · ${s.tenant_name}`} title="Report workspace">
        <Badge tone="ai">{engineLabel(s.narrative_engine)}</Badge>
        {can(me, "assistant:ask") && <a className="button ghost" href="#/assistant">Ask the Board Assistant</a>}
      </PageHeader>

      <section className="hero-card">
        <div className="hero-label">Executive narrative · generated from {s.tenant_name} records</div>
        <p className="hero-headline">{s.headline.text}</p>
        <Citations items={s.headline.citations} linkable={linkable} />
        <ul className="hero-narrative">
          {s.narrative.map((st, i) => (
            <li key={i}><span>{st.text}</span><Citations items={st.citations} linkable={linkable} /></li>
          ))}
        </ul>
      </section>

      <KpiTiles items={s.kpis} />

      <div className="grid two">
        <section className="card">
          <h3>Board Security Index</h3>
          <p className="muted">Weighted 0-100 composite of seven program dimensions</p>
          <Chart type="line" categories={s.trend.map((t) => t.label)} series={[{ name: "Board Security Index", values: s.trend.map((t) => t.score) }]} />
        </section>
        <section className="card">
          <h3>Residual risk exposure</h3>
          <p className="muted">Sum of likelihood x impact across open risks (lower is better)</p>
          <Chart type="bar" categories={s.trend.map((t) => t.label)} series={[{ name: "Risk exposure", values: s.trend.map((t) => t.risk_exposure) }]} />
        </section>
      </div>

      {types.data && (
        <section className="card">
          <div className="card-head">
            <div>
              <h3>Generate a board-ready report</h3>
              <p className="muted">Each report renders to PowerPoint and PDF from the same structured model, with evidence references.</p>
            </div>
            {!can(me, "reports:generate") && <Badge>Read-only role: open existing reports</Badge>}
          </div>
          {error && <div className="alert error">{error}</div>}
          <div className="report-grid">
            {types.data.map((t) => (
              <article key={t.key} className={`report-card ${t.key === "board_report" ? "featured" : ""}`}>
                <span className="report-icon" aria-hidden>{ICONS[t.key] ?? "•"}</span>
                <h4>{t.title}</h4>
                <p>{t.description}</p>
                <small>For: {t.audience}</small>
                <button
                  className={t.key === "board_report" ? "primary" : "secondary"}
                  disabled={!can(me, "reports:generate") || busy !== null}
                  onClick={() => generate(t.key)}
                >
                  {busy === t.key ? "Generating…" : "Generate"}
                </button>
              </article>
            ))}
          </div>
        </section>
      )}

      <div className="grid two">
        <section className="card">
          <h3>Top residual risks</h3>
          <ul className="rank">
            {s.top_risks.map((r) => (
              <li key={r.ref}>
                <span className="ref">{r.ref}</span>
                <span className="grow">{r.title}</span>
                <span className={`delta ${r.score > r.prior ? "up" : r.score < r.prior ? "down" : ""}`}>
                  {r.score > r.prior ? "▲ from" : r.score < r.prior ? "▼ from" : "unchanged at"} {r.prior}
                </span>
                <span className={`score ${r.above_appetite ? "bad" : ""}`}>{r.score}</span>
              </li>
            ))}
          </ul>
        </section>
        <section className="card">
          <h3>Vendor exposure</h3>
          <ul className="rank">
            {s.top_vendors.map((v) => (
              <li key={v.ref}>
                <span className="ref">{v.ref}</span>
                <span className="grow">{v.name}<small>{v.service}</small></span>
                <span className="meter"><span style={{ width: `${v.score}%` }} /></span>
                <span className={`score ${v.score >= 70 ? "bad" : ""}`}>{v.score}</span>
              </li>
            ))}
          </ul>
        </section>
      </div>
    </div>
  );
}
