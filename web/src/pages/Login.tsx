import { type FormEvent, useState } from "react";
import { api, session } from "../api";

// Demo accounts exist only in the fictional Brightpath Cloud (sample) tenant loaded by `boardguard load-sample`.
const DEMO = [
  { email: "ciso@brightpath.example", role: "Security lead" },
  { email: "board@brightpath.example", role: "Board member" },
  { email: "cfo@brightpath.example", role: "Executive" },
  { email: "admin@brightpath.example", role: "Administrator" },
];

export default function Login({ onSignedIn }: { onSignedIn: () => void }) {
  const [tenant, setTenant] = useState("brightpath");
  const [email, setEmail] = useState("ciso@brightpath.example");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const res = await api.login(tenant.trim(), email.trim(), password);
      session.set(res.access_token);
      onSignedIn();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="login">
      <section className="login-hero">
        <div className="brand big">
          <svg viewBox="0 0 32 32" aria-hidden className="logo">
            <path d="M16 4l10 4v7.5c0 6.2-4.2 10.8-10 12.9C10.2 26.3 6 21.7 6 15.5V8z" fill="none" stroke="#14b8a6" strokeWidth="2.4" strokeLinejoin="round" />
            <path d="M11.5 16l3.3 3.2 6-6.5" fill="none" stroke="#a5b4fc" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
          <span>BoardGuard <em>AI</em></span>
        </div>
        <h1>Board-ready security reporting, grounded in your own evidence.</h1>
        <p>
          Turn security, compliance, risk, incident and operational metrics into board decks, investor updates and
          audit status reports in minutes, and let directors ask questions in plain English.
        </p>
        <ul className="hero-points">
          <li><strong>7 report types</strong><span>PowerPoint and PDF from one structured model</span></li>
          <li><strong>Every sentence cited</strong><span>Narratives trace back to risks, findings, vendors and KPIs</span></li>
          <li><strong>Runs locally</strong><span>Deterministic narrative engine; optional LLM via LangChain</span></li>
        </ul>
      </section>
      <section className="login-panel">
        <form onSubmit={submit} className="card login-card">
          <h2>Sign in</h2>
          <p className="muted">Use a demo account from the fictional Brightpath Cloud (sample) workspace.</p>
          <label>Workspace<input value={tenant} onChange={(e) => setTenant(e.target.value)} autoComplete="organization" /></label>
          <label>Email<input type="email" value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="username" /></label>
          <label>Password<input type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" required /></label>
          {error && <div className="alert error">{error}</div>}
          <button className="primary" disabled={busy}>{busy ? "Signing in…" : "Sign in"}</button>
          <div className="demo">
            <small>Demo accounts (password in the README)</small>
            <div className="demo-list">
              {DEMO.map((d) => (
                <button type="button" key={d.email} className={`chip ${email === d.email ? "on" : ""}`} onClick={() => setEmail(d.email)}>
                  {d.role}
                </button>
              ))}
            </div>
          </div>
        </form>
        <p className="fineprint">Sample figures are illustrative internal metrics, not an audit opinion or investment advice.</p>
      </section>
    </div>
  );
}
