import { type FormEvent, useState } from "react";
import { api, can, type AuditEvent, type Me, type Role, type Summary, type User } from "../api";
import { Badge, PageHeader, engineLabel, useApi } from "../components";

const ROLES: Role[] = ["admin", "security_lead", "analyst", "executive", "board_member"];

function Users() {
  const { data, error, reload } = useApi<User[]>("/admin/users");
  const [form, setForm] = useState({ email: "", display_name: "", role: "board_member" as Role, password: "" });
  const [msg, setMsg] = useState<string | null>(null);
  const update = async (u: User, body: Partial<User>) => {
    try { await api.patch(`/admin/users/${u.id}`, body); reload(); } catch (e) { setMsg((e as Error).message); }
  };
  const create = async (e: FormEvent) => {
    e.preventDefault();
    try {
      await api.post("/admin/users", form);
      setForm({ email: "", display_name: "", role: "board_member", password: "" });
      setMsg("User created.");
      reload();
    } catch (err) { setMsg((err as Error).message); }
  };
  return (
    <section className="card">
      <h3>Users and roles</h3>
      {error && <div className="alert error">{error}</div>}
      {msg && <div className="alert">{msg}</div>}
      <div className="table-wrap">
        <table>
          <thead><tr><th>Name</th><th>Email</th><th>Role</th><th>Status</th></tr></thead>
          <tbody>
            {(data ?? []).map((u) => (
              <tr key={u.id}>
                <td><strong>{u.display_name}</strong><br /><small className="muted">{u.title}</small></td>
                <td>{u.email}</td>
                <td>
                  <select value={u.role} onChange={(e) => update(u, { role: e.target.value as Role })}>
                    {ROLES.map((r) => <option key={r} value={r}>{r.replace("_", " ")}</option>)}
                  </select>
                </td>
                <td>
                  <button className="link" onClick={() => update(u, { is_active: !u.is_active })}>
                    {u.is_active ? "Active · deactivate" : "Inactive · activate"}
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <form className="inline-form" onSubmit={create}>
        <input placeholder="Email" type="email" required value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} />
        <input placeholder="Display name" required value={form.display_name} onChange={(e) => setForm({ ...form, display_name: e.target.value })} />
        <select value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value as Role })}>
          {ROLES.map((r) => <option key={r} value={r}>{r.replace("_", " ")}</option>)}
        </select>
        <input placeholder="Initial password (12+ characters)" type="password" minLength={12} required value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} />
        <button className="secondary">Add user</button>
      </form>
    </section>
  );
}

function AuditTrail() {
  const { data, error } = useApi<AuditEvent[]>("/admin/audit-log?limit=25");
  return (
    <section className="card">
      <h3>Audit log</h3>
      {error && <div className="alert error">{error}</div>}
      <div className="table-wrap">
        <table>
          <thead><tr><th>When</th><th>Action</th><th>Entity</th><th>Detail</th></tr></thead>
          <tbody>
            {(data ?? []).map((e) => (
              <tr key={e.id}>
                <td>{new Date(e.created_at).toLocaleString()}</td>
                <td><code>{e.action}</code></td>
                <td>{e.entity}</td>
                <td className="muted">{Object.entries(e.detail).map(([k, v]) => `${k}: ${String(v)}`).join(", ")}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

export default function Settings({ me }: { me: Me }) {
  const summary = useApi<Summary>(can(me, "summary:view") ? "/summary" : null);
  return (
    <div className="page">
      <PageHeader eyebrow={me.tenant_name} title="Settings" />
      <div className="grid two">
        <section className="card">
          <h3>Your access</h3>
          <p><strong>{me.user.display_name}</strong> · {me.user.email}</p>
          <p className="muted">{me.user.title}</p>
          <div className="perm-list">{me.permissions.map((p) => <Badge key={p}>{p}</Badge>)}</div>
        </section>
        <section className="card">
          <h3>AI narrative engine</h3>
          {summary.data && (
            <>
              <p><Badge tone="ai">{engineLabel(summary.data.narrative_engine)}</Badge></p>
              <p className="muted">
                {summary.data.llm_configured
                  ? "An OpenAI-compatible model rephrases grounded statements through LangChain. Output that adds numbers or record references is discarded."
                  : "Deterministic local engine: no API key, no data leaves this deployment. Set BG_LLM_PROVIDER=openai_compatible to enable optional LLM phrasing."}
              </p>
            </>
          )}
        </section>
      </div>
      {can(me, "users:manage") && <Users />}
      {can(me, "audit_log:view") && <AuditTrail />}
    </div>
  );
}
