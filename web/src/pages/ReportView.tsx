import { useState } from "react";
import { api, can, type Me, type Report } from "../api";
import { Badge, Citations, Loading, PageHeader, SectionView, engineLabel, useApi } from "../components";

export default function ReportView({ id, me }: { id: string; me: Me }) {
  const { data, error } = useApi<Report>(`/reports/${id}`);
  const [busy, setBusy] = useState<string | null>(null);
  const [dlError, setDlError] = useState<string | null>(null);
  if (!data) return <Loading error={error} />;
  const d = data.document;
  const linkable = can(me, "evidence:view");

  const download = async (format: "pptx" | "pdf") => {
    setBusy(format);
    setDlError(null);
    try {
      await api.download(`/reports/${id}/download?format=${format}`, `${d.report_type}.${format}`);
    } catch (e) {
      setDlError((e as Error).message);
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="page">
      <PageHeader eyebrow={`Report preview · ${d.period_label}`} title={d.title}>
        <a className="button ghost" href="#/reports">All reports</a>
        <button className="secondary" onClick={() => download("pdf")} disabled={busy !== null}>
          {busy === "pdf" ? "Rendering…" : "Download PDF"}
        </button>
        <button className="primary" onClick={() => download("pptx")} disabled={busy !== null}>
          {busy === "pptx" ? "Rendering…" : "Download PowerPoint"}
        </button>
      </PageHeader>
      {dlError && <div className="alert error">{dlError}</div>}

      <section className="cover">
        <div className="cover-brand">BOARDGUARD AI</div>
        <h2>{d.title}</h2>
        <div className="cover-sub">{d.subtitle} · Prepared for {d.audience}</div>
        <div className="cover-headline">
          <small>Headline</small>
          <p>{d.headline.text}</p>
          <Citations items={d.headline.citations} linkable={linkable} />
        </div>
        <div className="cover-foot">
          <span>Generated {new Date(d.generated_at).toLocaleDateString(undefined, { day: "numeric", month: "long", year: "numeric" })}</span>
          <Badge tone="ai">{engineLabel(d.narrative_engine)}</Badge>
          {d.is_sample && <span className="sample-pill">Sample data · fictional organization</span>}
        </div>
      </section>

      {d.sections.map((s, i) => <SectionView key={i} section={s} index={i} linkable={linkable} />)}

      <section className="slide basis">
        <h3>Basis of preparation</h3>
        <p>{d.disclaimer}</p>
      </section>
    </div>
  );
}
