import { useEffect } from "react";
import { Badge, Loading, PageHeader, useApi } from "../components";

const TABS: { key: string; label: string; columns: [string, string][] }[] = [
  { key: "risks", label: "Risks", columns: [["ref", "Ref"], ["title", "Risk"], ["category", "Category"], ["score", "Score"], ["prior_score", "Prior"], ["appetite", "Appetite"], ["owner", "Owner"], ["treatment", "Treatment"]] },
  { key: "findings", label: "Audit findings", columns: [["ref", "Ref"], ["framework", "Framework"], ["title", "Finding"], ["severity", "Severity"], ["status", "Status"], ["due_date", "Due"], ["owner", "Owner"]] },
  { key: "controls", label: "Controls", columns: [["ref", "Ref"], ["title", "Control"], ["status", "Status"], ["last_tested", "Last tested"], ["owner", "Owner"]] },
  { key: "vendors", label: "Vendors", columns: [["ref", "Ref"], ["name", "Vendor"], ["service", "Service"], ["tier", "Tier"], ["data_access", "Data access"], ["exposure", "Exposure"], ["last_assessed", "Last assessed"]] },
  { key: "incidents", label: "Incidents", columns: [["ref", "Ref"], ["title", "Incident"], ["severity", "Severity"], ["status", "Status"], ["detected_at", "Detected"], ["customer_impact", "Customer impact"]] },
  { key: "metrics", label: "KPI snapshots", columns: [["ref", "Ref"], ["label", "Indicator"], ["period", "Quarter"], ["value", "Value"]] },
];

type Row = Record<string, unknown>;

function show(key: string, value: unknown) {
  if (value === null || value === undefined) return "—";
  if (typeof value === "boolean") return value ? "Yes" : "No";
  if (key === "detected_at") return new Date(String(value)).toLocaleDateString();
  if (key === "status" || key === "severity") return String(value).replace(/_/g, " ");
  return String(value);
}

export default function Evidence({ kind, highlight }: { kind?: string; highlight: string | null }) {
  const tab = TABS.find((t) => t.key === kind) ?? TABS[0];
  const { data, error } = useApi<{ count: number; items: Row[] }>(`/evidence/${tab.key}`);
  useEffect(() => {
    if (highlight && data) document.getElementById(`row-${highlight}`)?.scrollIntoView({ block: "center" });
  }, [highlight, data]);

  return (
    <div className="page">
      <PageHeader eyebrow="Source records behind every citation" title="Evidence">
        {highlight && <Badge tone="ai">Showing {highlight}</Badge>}
      </PageHeader>
      <div className="tabs">
        {TABS.map((t) => <a key={t.key} href={`#/evidence/${t.key}`} className={t === tab ? "active" : ""}>{t.label}</a>)}
      </div>
      {!data ? <Loading error={error} /> : (
        <section className="card">
          <p className="muted">{data.count} records</p>
          <div className="table-wrap">
            <table>
              <thead><tr>{tab.columns.map(([, label]) => <th key={label}>{label}</th>)}</tr></thead>
              <tbody>
                {data.items.map((row) => (
                  <tr key={String(row.ref)} id={`row-${String(row.ref)}`} className={row.ref === highlight ? "highlight" : ""}>
                    {tab.columns.map(([key]) => (
                      <td key={key} className={(row.overdue && key === "due_date") || (key === "customer_impact" && row[key]) ? "bad" : ""}>
                        {key === "ref" ? <strong>{show(key, row[key])}</strong> : show(key, row[key])}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </div>
  );
}
