"""Board Assistant: answers directors' questions from the tenant's own records, with citations.

Routing is a transparent keyword intent classifier, so behavior is predictable and auditable. Each
intent retrieves facts through ``app.services.analytics`` and composes a grounded answer; the optional
LLM layer may only rephrase it (see ``app.ai.engine``).
"""

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from app.ai import narrative
from app.ai.engine import NarrativeEngine
from app.ai.narrative import lc_first
from app.services.analytics import (
    DIMENSIONS,
    Citation,
    TenantData,
    audit_readiness,
    incident_summary,
    metric_citation,
    quarter_label,
    risk_trend,
    security_index,
    top_risks,
    vendor_exposure,
)


@dataclass
class Answer:
    intent: str
    answer: str
    bullets: list[str]
    citations: list[Citation]
    table: dict[str, Any] | None = None
    engine: str = "local-rules-v1"
    follow_ups: list[str] = field(default_factory=list)


INTENTS: list[tuple[str, re.Pattern[str]]] = [
    ("audit_readiness", re.compile(r"audit|soc ?2|iso|complian|certif|finding|control", re.I)),
    ("vendor_exposure", re.compile(r"vendor|supplier|third[- ]party|partner", re.I)),
    (
        "risk_trend",
        re.compile(
            r"(risk).*(change|trend|over time|since|improv|wors)|(change|trend|over time).*risk", re.I
        ),
    ),
    ("top_risks", re.compile(r"top risk|biggest risk|key risk|main risk|risks?\b|worr|threat", re.I)),
    ("incidents", re.compile(r"incident|breach|outage|attack|event", re.I)),
    ("posture", re.compile(r"matur|posture|score|index|how (are|is) (we|our)|secure", re.I)),
]

FOLLOW_UPS = {
    "top_risks": ["How has risk changed over time?", "What vendors create the most exposure?"],
    "audit_readiness": ["What are our top risks?", "Did we have any significant incidents this quarter?"],
    "vendor_exposure": ["Are we audit ready?", "What are our top risks?"],
    "risk_trend": ["What are our top risks?", "How mature is our security program?"],
    "incidents": ["How mature is our security program?", "Are we audit ready?"],
    "posture": ["How has risk changed over time?", "Are we audit ready?"],
}


def classify(question: str) -> str:
    for intent, pattern in INTENTS:
        if pattern.search(question):
            return intent
    return "unknown"


def _top_risks(data: TenantData) -> Answer:
    views = top_risks(data, 5)
    above = [v for v in views if v.above_appetite]
    lead = views[0]
    text = (
        f"Your top risk is {lead.risk.ref} {lc_first(lead.risk.title)} with a residual score of {lead.score} of 25. "
        + (
            f"{len(above)} of the top {len(views)} risks sit above the board's risk appetite."
            if above
            else "All of the top risks are within the board's risk appetite."
        )
    )
    bullets = [
        f"{v.risk.ref} {v.risk.title}: score {v.score} ({'up' if v.delta > 0 else 'down' if v.delta < 0 else 'flat'} "
        f"from {v.prior_score}), owner {v.risk.owner}{', above appetite' if v.above_appetite else ''}"
        for v in views
    ]
    table = {
        "columns": ["Ref", "Risk", "Score", "Prior", "Appetite", "Owner"],
        "rows": [
            [v.risk.ref, v.risk.title, str(v.score), str(v.prior_score), str(v.risk.appetite), v.risk.owner]
            for v in views
        ],
    }
    return Answer("top_risks", text, bullets, [v.citation for v in views], table)


def _audit(data: TenantData) -> Answer:
    r = audit_readiness(data)
    parts = [
        f"{fw.framework}: {fw.status.lower()} ({fw.score:.0f}% control effectiveness)" for fw in r.frameworks
    ]
    verdict = {
        "Audit ready": "Yes.",
        "Ready with exceptions": "Mostly, with exceptions to close first.",
        "Not ready": "Not yet.",
    }.get(r.overall, "There is not enough control data to say.")
    text = f"{verdict} {'; '.join(parts)}."
    bullets = [s.text for s in narrative.audit_statements(data)]
    for f in r.open_findings:
        overdue = " (overdue)" if f in r.overdue_findings else ""
        bullets.append(f"{f.ref} [{f.severity}] {f.title}, due {f.due_date.isoformat()}{overdue}")
    text += " This is an internal readiness view, not an audit opinion."
    cites = [Citation(f.ref, "finding", f.title) for f in r.open_findings]
    cites += [Citation(f"{c.framework} {c.ref}", "control", c.title) for fw in r.frameworks for c in fw.gaps]
    return Answer("audit_readiness", text, bullets, cites)


def _vendors(data: TenantData) -> Answer:
    ranked = vendor_exposure(data)[:5]
    lead = ranked[0]
    text = (
        f"{lead.vendor.name} ({lead.vendor.service.lower()}) creates the most exposure with a score of "
        f"{lead.score} of 100, followed by {ranked[1].vendor.name} ({ranked[1].score})."
    )
    bullets = [f"{e.vendor.name} ({e.vendor.ref}), score {e.score}: {', '.join(e.drivers)}" for e in ranked]
    table = {
        "columns": ["Ref", "Vendor", "Service", "Tier", "Exposure"],
        "rows": [
            [e.vendor.ref, e.vendor.name, e.vendor.service, str(e.vendor.tier), str(e.score)] for e in ranked
        ],
    }
    return Answer("vendor_exposure", text, bullets, [e.citation for e in ranked], table)


def _trend(data: TenantData) -> Answer:
    t = risk_trend(data)
    statements = narrative.risk_statements(data)
    text = (
        f"Risk is trending down. Aggregate residual exposure moved from {t.first:.0f} in "
        f"{quarter_label(data.periods[0])} to {t.current:.0f} in {quarter_label(data.current)}, "
        f"a {abs(t.total_pct):.0f}% {'reduction' if t.total_pct < 0 else 'increase'}."
        if t.total_pct < 0
        else f"Risk is not improving. Aggregate residual exposure moved from {t.first:.0f} to {t.current:.0f}."
    )
    bullets = [s.text for s in statements[2:]] + [
        f"{quarter_label(p)}: exposure {v:.0f}, Board Security Index {security_index(data, p).score:.1f}"
        for p, v in t.series
    ]
    cites = [metric_citation("risk_exposure", p) for p, _ in t.series]
    cites += [c for s in statements[2:] for c in s.citations]
    table = {
        "columns": ["Quarter", "Risk exposure", "Board Security Index"],
        "rows": [[quarter_label(p), f"{v:.0f}", f"{security_index(data, p).score:.1f}"] for p, v in t.series],
    }
    return Answer("risk_trend", text, bullets, cites, table)


def _incidents(data: TenantData) -> Answer:
    s = incident_summary(data)
    statements = narrative.incident_statements(data)
    sev12 = [i for i in s.incidents if i.severity in ("sev1", "sev2")]
    bullets = [f"{i.ref} [{i.severity}, {i.status}] {i.title}: {i.summary}" for i in s.incidents]
    text = statements[0].text + (
        f" {len(sev12)} {'was' if len(sev12) == 1 else 'were'} severity 1 or 2, and {len(s.open)} "
        f"{'remains' if len(s.open) == 1 else 'remain'} open or contained."
        if s.incidents
        else ""
    )
    return Answer("incidents", text, bullets, [c for st in statements for c in st.citations])


def _posture(data: TenantData) -> Answer:
    head = narrative.maturity_headline(data)
    post = narrative.posture_statement(data)
    idx = security_index(data)
    bullets = [s.text for s in narrative.kpi_highlights(data)] + [
        f"{d.label}: {idx.dimensions[d.key]:.0f} / 100" for d in DIMENSIONS
    ]
    cites = head.citations + post.citations + [c for s in narrative.kpi_highlights(data) for c in s.citations]
    return Answer("posture", f"{head.text} {post.text}", bullets, cites)


HANDLERS: dict[str, Callable[[TenantData], Answer]] = {
    "top_risks": _top_risks,
    "audit_readiness": _audit,
    "vendor_exposure": _vendors,
    "risk_trend": _trend,
    "incidents": _incidents,
    "posture": _posture,
}


def ask(data: TenantData, question: str, engine: NarrativeEngine | None = None) -> Answer:
    intent = classify(question)
    handler = HANDLERS.get(intent)
    if handler is None:
        return Answer(
            "unknown",
            "I can answer questions about top risks, audit readiness, vendor exposure, risk trends, incidents "
            "and program maturity from your own data. Try one of the suggested questions.",
            [],
            [],
            follow_ups=["What are our top risks?", "Are we audit ready?"],
        )
    result = handler(data)
    result.follow_ups = FOLLOW_UPS[intent]
    unique: dict[str, Citation] = {}
    for c in result.citations:
        unique.setdefault(c.ref, c)
    result.citations = list(unique.values())
    if engine is not None:
        facts = result.bullets + [f"{c.label} [{c.ref}]" for c in result.citations]
        result.answer, result.engine = engine.answer(
            tenant=data.tenant.name, question=question, draft=result.answer, facts=facts
        )
    return result
