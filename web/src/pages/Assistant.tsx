import { type FormEvent, useEffect, useRef, useState } from "react";
import { api, can, type Answer, type Me } from "../api";
import { Badge, Citations, DataTable, PageHeader, engineLabel, useApi } from "../components";

interface Turn { question: string; answer?: Answer; error?: string }

export default function Assistant({ me, initial }: { me: Me; initial: string | null }) {
  const examples = useApi<{ intent: string; text: string }[]>("/assistant/examples");
  const [turns, setTurns] = useState<Turn[]>([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const asked = useRef(false);
  const end = useRef<HTMLDivElement>(null);
  const linkable = can(me, "evidence:view");

  const ask = async (question: string) => {
    if (!question.trim() || busy) return;
    setBusy(true);
    setText("");
    setTurns((t) => [...t, { question }]);
    try {
      const answer = await api.post<Answer>("/assistant/ask", { question });
      setTurns((t) => t.map((x, i) => (i === t.length - 1 ? { ...x, answer } : x)));
    } catch (e) {
      setTurns((t) => t.map((x, i) => (i === t.length - 1 ? { ...x, error: (e as Error).message } : x)));
    } finally {
      setBusy(false);
    }
  };

  useEffect(() => {
    if (initial && !asked.current) { asked.current = true; void ask(initial); }
  }, [initial]);
  useEffect(() => { end.current?.scrollIntoView({ block: "end" }); }, [turns]);

  const submit = (e: FormEvent) => { e.preventDefault(); void ask(text); };

  return (
    <div className="page assistant">
      <PageHeader eyebrow={me.tenant_name} title="Board Assistant">
        <Badge tone="ai">Answers cite your records</Badge>
      </PageHeader>
      <div className="chat">
        {turns.length === 0 && (
          <div className="chat-empty">
            <div className="spark" aria-hidden>✦</div>
            <h2>Ask about risk, readiness and exposure</h2>
            <p className="muted">Answers are computed from {me.tenant_name} risks, controls, findings, incidents, vendors and KPIs, with a citation for each fact.</p>
          </div>
        )}
        {turns.map((t, i) => (
          <div key={i} className="turn">
            <div className="bubble user">{t.question}</div>
            {t.error && <div className="alert error">{t.error}</div>}
            {!t.answer && !t.error && <div className="bubble bot typing"><span /><span /><span /></div>}
            {t.answer && (
              <div className="bubble bot">
                <div className="bot-head">
                  <span className="bot-name">BoardGuard Assistant</span>
                  <Badge tone="ai">{engineLabel(t.answer.engine)}</Badge>
                </div>
                <p className="answer">{t.answer.answer}</p>
                {t.answer.table ? (
                  <DataTable columns={t.answer.table.columns} rows={t.answer.table.rows} />
                ) : (
                  t.answer.bullets.length > 0 && <ul className="answer-bullets">{t.answer.bullets.map((b, j) => <li key={j}>{b}</li>)}</ul>
                )}
                {t.answer.table && t.answer.bullets.length > 0 && (
                  <details><summary>Detail</summary><ul className="answer-bullets">{t.answer.bullets.map((b, j) => <li key={j}>{b}</li>)}</ul></details>
                )}
                <div className="sources"><small>Sources</small><Citations items={t.answer.citations} linkable={linkable} /></div>
                {i === turns.length - 1 && t.answer.follow_ups.length > 0 && (
                  <div className="follow">
                    {t.answer.follow_ups.map((f) => <button key={f} className="chip" onClick={() => ask(f)}>{f}</button>)}
                  </div>
                )}
              </div>
            )}
          </div>
        ))}
        <div ref={end} />
      </div>
      <div className="composer">
        <div className="suggestions">
          {(examples.data ?? []).slice(0, 4).map((e) => (
            <button key={e.text} className="chip" onClick={() => ask(e.text)} disabled={busy}>{e.text}</button>
          ))}
        </div>
        <form onSubmit={submit}>
          <input value={text} onChange={(e) => setText(e.target.value)} placeholder="Ask a board-level question, e.g. Are we audit ready?" maxLength={500} />
          <button className="primary" disabled={busy || !text.trim()}>Ask</button>
        </form>
        <p className="fineprint">Internal management metrics. Not an audit opinion, legal advice or investment advice.</p>
      </div>
    </div>
  );
}
