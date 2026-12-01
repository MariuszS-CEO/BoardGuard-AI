import { type ReactNode, useCallback, useEffect, useState } from "react";
import { api, can, type Me, session } from "./api";
import Assistant from "./pages/Assistant";
import Evidence from "./pages/Evidence";
import Login from "./pages/Login";
import ReportView from "./pages/ReportView";
import Reports from "./pages/Reports";
import Settings from "./pages/Settings";
import Workspace from "./pages/Workspace";

interface Route { path: string; label: string; icon: string; perm: string | null; render: (me: Me, rest: string[], query: URLSearchParams) => ReactNode }

const ROUTES: Route[] = [
  { path: "workspace", label: "Report workspace", icon: "▦", perm: "summary:view", render: (me) => <Workspace me={me} /> },
  {
    path: "reports", label: "Reports", icon: "▤", perm: "reports:view",
    render: (me, rest) => (rest[0] ? <ReportView id={rest[0]} me={me} /> : <Reports me={me} />),
  },
  { path: "assistant", label: "Board Assistant", icon: "✦", perm: "assistant:ask", render: (me, _r, q) => <Assistant me={me} initial={q.get("q")} /> },
  { path: "evidence", label: "Evidence", icon: "◎", perm: "evidence:view", render: (_m, rest, q) => <Evidence kind={rest[0]} highlight={q.get("ref")} /> },
  { path: "settings", label: "Settings", icon: "⚙", perm: null, render: (me) => <Settings me={me} /> },
];

function parseHash() {
  const raw = window.location.hash.replace(/^#\/?/, "");
  const [path, query = ""] = raw.split("?");
  return { parts: path.split("/").filter(Boolean), query: new URLSearchParams(query) };
}

const ROLE_LABEL: Record<string, string> = {
  admin: "Administrator", security_lead: "Security lead", analyst: "Analyst", executive: "Executive", board_member: "Board member",
};

export default function App() {
  const [me, setMe] = useState<Me | null>(null);
  const [checked, setChecked] = useState(false);
  const [loc, setLoc] = useState(parseHash());

  const loadMe = useCallback(() => {
    if (!session.get()) { setChecked(true); return; }
    api.me().then(setMe, () => session.clear()).finally(() => setChecked(true));
  }, []);

  useEffect(() => {
    loadMe();
    const onHash = () => setLoc(parseHash());
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, [loadMe]);

  if (!checked) return null;
  if (!me) return <Login onSignedIn={loadMe} />;

  const allowed = ROUTES.filter((r) => r.perm === null || can(me, r.perm));
  const route = allowed.find((r) => r.path === loc.parts[0]) ?? allowed[0];
  const signOut = async () => { await api.logout().catch(() => undefined); session.clear(); setMe(null); };
  const initials = me.user.display_name.split(" ").map((w) => w[0]).slice(0, 2).join("");

  return (
    <div className="shell">
      <aside className="sidebar">
        <div className="brand">
          <svg viewBox="0 0 32 32" aria-hidden className="logo">
            <path d="M16 4l10 4v7.5c0 6.2-4.2 10.8-10 12.9C10.2 26.3 6 21.7 6 15.5V8z" fill="none" stroke="#14b8a6" strokeWidth="2.4" strokeLinejoin="round" />
            <path d="M11.5 16l3.3 3.2 6-6.5" fill="none" stroke="#a5b4fc" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
          <span>BoardGuard <em>AI</em></span>
        </div>
        <div className="tenant">
          <small>Workspace</small>
          <strong>{me.tenant_name}</strong>
          {me.is_sample && <span className="sample-tag">Fictional sample data</span>}
        </div>
        <nav>
          {allowed.map((r) => (
            <a key={r.path} href={`#/${r.path}`} className={r === route ? "active" : ""}>
              <span className="nav-icon" aria-hidden>{r.icon}</span>{r.label}
            </a>
          ))}
        </nav>
        <div className="who">
          <span className="avatar" aria-hidden>{initials}</span>
          <div>
            <strong>{me.user.display_name}</strong>
            <small>{ROLE_LABEL[me.user.role] ?? me.user.role}</small>
          </div>
          <button className="link" onClick={signOut}>Sign out</button>
        </div>
      </aside>
      <main key={loc.parts.join("/")}>{route.render(me, loc.parts.slice(1), loc.query)}</main>
    </div>
  );
}
