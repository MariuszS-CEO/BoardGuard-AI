import { type Me, type ReportSummary } from "../api";
import { Badge, Loading, PageHeader, engineLabel, useApi } from "../components";

export default function Reports({ me }: { me: Me }) {
  const { data, error } = useApi<ReportSummary[]>("/reports");
  if (!data) return <Loading error={error} />;
  return (
    <div className="page">
      <PageHeader eyebrow={me.tenant_name} title="Report history">
        {me.permissions.includes("reports:generate") && <a className="button primary" href="#/workspace">New report</a>}
      </PageHeader>
      <section className="card">
        {data.length === 0 ? (
          <div className="empty">
            <h3>No reports yet</h3>
            <p className="muted">Generate a board report from the workspace. Every report is stored with its evidence so it can be re-downloaded later.</p>
          </div>
        ) : (
          <div className="table-wrap">
            <table>
              <thead><tr><th>Report</th><th>Period</th><th>Narrative</th><th>Generated</th><th>By</th><th /></tr></thead>
              <tbody>
                {data.map((r) => (
                  <tr key={r.id}>
                    <td><a href={`#/reports/${r.id}`}><strong>{r.title}</strong></a></td>
                    <td>{r.period}</td>
                    <td><Badge tone="ai">{engineLabel(r.narrative_engine)}</Badge></td>
                    <td>{new Date(r.created_at).toLocaleString()}</td>
                    <td>{r.created_by_name ?? "—"}</td>
                    <td><a className="button ghost small" href={`#/reports/${r.id}`}>Open</a></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
