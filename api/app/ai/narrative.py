"""Local narrative engine: deterministic natural-language generation from analytics facts.

Each function returns ``Statement`` objects that carry their citations, so reports and assistant
answers can show exactly which metric snapshot or register entry a sentence came from.
"""

from dataclasses import dataclass, field

from app.services.analytics import (
    DIMENSIONS,
    METRICS,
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
class Statement:
    text: str
    citations: list[Citation] = field(default_factory=list)


# How a dimension is described when it drives the quarter's change.
DRIVER_PHRASES: dict[str, tuple[str, str]] = {
    "vulnerability": ("accelerated vulnerability remediation", "slower vulnerability remediation"),
    "third_party": ("stronger vendor governance practices", "weaker vendor governance practices"),
    "identity": ("broader multi-factor authentication coverage", "gaps in multi-factor authentication"),
    "endpoint": ("wider endpoint protection coverage", "reduced endpoint protection coverage"),
    "detection": ("faster threat detection and containment", "slower threat detection and containment"),
    "resilience": ("more reliable recovery testing", "less reliable recovery testing"),
}


VENDOR_THEMES = (
    ("restricted", "access to sensitive data"),
    ("confidential", "access to sensitive data"),
    ("open finding", "open assessment findings"),
    ("assessment older", "overdue reassessments"),
    ("never assessed", "overdue reassessments"),
    ("assurance", "missing independent assurance"),
    ("single point", "vendor concentration"),
)


def _join(parts: list[str]) -> str:
    if len(parts) <= 1:
        return "".join(parts)
    return ", ".join(parts[:-1]) + " and " + parts[-1]


def _pct_change(new: float, old: float) -> float:
    return (new - old) / old * 100 if old else 0.0


def lc_first(title: str) -> str:
    """Lower-case a title for use mid-sentence without breaking acronyms (AI, APIs, SOC)."""
    first, _, rest = title.partition(" ")
    if len(first) > 1 and first[1:].lower() != first[1:]:
        return title
    return first[:1].lower() + first[1:] + (" " + rest if rest else "")


def _count(n: int, noun: str) -> str:
    words = ["no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine"]
    return f"{words[n] if n < len(words) else n} {noun}{'' if n == 1 else 's'}"


def maturity_headline(data: TenantData) -> Statement:
    """One-sentence board headline, e.g. 'Cybersecurity maturity improved significantly through ...'."""
    now, before = security_index(data), security_index(data, data.prior)
    delta = now.score - before.score
    if delta >= 5:
        verb = "improved significantly"
    elif delta >= 2:
        verb = "improved"
    elif delta > -2:
        verb = "held steady"
    elif delta > -5:
        verb = "declined"
    else:
        verb = "declined significantly"
    changes = {
        d.key: now.contribution(d.key) - before.contribution(d.key)
        for d in DIMENSIONS
        if d.key in DRIVER_PHRASES
    }
    improving = delta >= 0
    ranked = sorted(changes.items(), key=lambda kv: -kv[1] if improving else kv[1])
    drivers = [k for k, v in ranked if (v > 0.25 if improving else v < -0.25)][:2]
    cites = [metric_citation("maturity_score", data.current)]
    for key in drivers:
        dim = next(d for d in DIMENSIONS if d.key == key)
        cites += [metric_citation(m, data.current) for m in dim.metrics]
    if not drivers:
        return Statement(f"Cybersecurity maturity {verb} quarter over quarter.", cites)
    connector = "through" if improving else "as a result of"
    phrases = [DRIVER_PHRASES[k][0 if improving else 1] for k in drivers]
    return Statement(f"Cybersecurity maturity {verb} {connector} {_join(phrases)}.", cites)


def posture_statement(data: TenantData) -> Statement:
    now, before = security_index(data), security_index(data, data.prior)
    mat, mat_prior = data.value("maturity_score"), data.value("maturity_score", data.prior)
    direction = (
        "rose" if now.score > before.score else "fell" if now.score < before.score else "was unchanged"
    )
    return Statement(
        f"The Board Security Index {direction} from {before.score:.1f} to {now.score:.1f} in "
        f"{quarter_label(data.current)}, while program maturity moved from {mat_prior:.1f} to {mat:.1f} "
        "on a five-point scale aligned to NIST CSF 2.0.",
        [metric_citation("maturity_score", data.current), metric_citation("maturity_score", data.prior)],
    )


def kpi_highlights(data: TenantData, limit: int = 3) -> list[Statement]:
    """The KPIs that moved most in the right (or wrong) direction this quarter."""
    moves = []
    for key, m in METRICS.items():
        if key in ("risk_exposure", "maturity_score") or key not in data.series:
            continue
        cur, pri = data.value(key), data.value(key, data.prior)
        if pri == 0 or cur == pri:
            continue
        rel = abs(_pct_change(cur, pri))
        good = (cur > pri) == m.higher_is_better
        moves.append((rel, good, key, cur, pri))
    moves.sort(key=lambda t: -t[0])
    out = []
    for _rel, good, key, cur, pri in moves[:limit]:
        m = METRICS[key]
        verb = "improved" if good else "worsened"
        out.append(
            Statement(
                f"{m.label} {verb} from {m.fmt(pri)} to {m.fmt(cur)}.",
                [metric_citation(key, data.current), metric_citation(key, data.prior)],
            )
        )
    return out


def risk_statements(data: TenantData) -> list[Statement]:
    trend = risk_trend(data)
    tops = top_risks(data, 3)
    change = trend.qoq_pct
    move = "fell" if change < 0 else "rose" if change > 0 else "was flat"
    out = [
        Statement(
            f"Aggregate residual risk exposure {move} {abs(change):.0f}% quarter over quarter "
            f"({trend.prior:.0f} to {trend.current:.0f}) and is {abs(trend.total_pct):.0f}% "
            f"{'lower' if trend.total_pct < 0 else 'higher'} than {quarter_label(data.periods[0])}.",
            [
                metric_citation("risk_exposure", data.current),
                metric_citation("risk_exposure", data.periods[0]),
            ],
        )
    ]
    if tops:
        lead = tops[0]
        appetite = "above" if lead.above_appetite else "within"
        out.append(
            Statement(
                f"The highest residual risk is {lead.risk.ref} {lc_first(lead.risk.title)} (score {lead.score} of 25), "
                f"which is {appetite} the board's appetite of {lead.risk.appetite}.",
                [lead.citation],
            )
        )
    if trend.increased:
        names = [f"{v.risk.ref} {lc_first(v.risk.title)}" for v in trend.increased[:2]]
        out.append(
            Statement(
                f"{_count(len(trend.increased), 'risk').capitalize()} increased this quarter, led by {_join(names)}.",
                [v.citation for v in trend.increased[:2]],
            )
        )
    if trend.decreased:
        best = trend.decreased[0]
        out.append(
            Statement(
                f"The largest reduction was {best.risk.ref} {lc_first(best.risk.title)}, down from "
                f"{best.prior_score} to {best.score}.",
                [best.citation],
            )
        )
    return out


def audit_statements(data: TenantData) -> list[Statement]:
    readiness = audit_readiness(data)
    out = []
    for fw in sorted(readiness.frameworks, key=lambda f: f.score):
        parts = [f"{fw.framework} is {fw.status.lower()} at {fw.score:.0f}% control effectiveness"]
        highs = [f for f in fw.open_findings if f.severity in ("high", "critical")]
        if highs:
            parts.append(
                f"{_count(len(highs), 'high-severity finding')} in remediation ({', '.join(f.ref for f in highs)})"
            )
        if fw.overdue_findings:
            parts.append(
                f"{_count(len(fw.overdue_findings), 'overdue finding')} ({', '.join(f.ref for f in fw.overdue_findings)})"
            )
        untested = [c for c in fw.gaps if c.status == "not_tested"]
        if untested:
            parts.append(f"{_count(len(untested), 'control')} not yet tested")
        cites = [Citation(f.ref, "finding", f.title) for f in fw.open_findings]
        cites += [Citation(f"{c.framework} {c.ref}", "control", c.title) for c in fw.gaps]
        out.append(Statement(_join(parts) + ".", cites))
    return out


def vendor_statements(data: TenantData) -> list[Statement]:
    ranked = vendor_exposure(data)
    if not ranked:
        return []
    top = ranked[:2]
    names = [f"{e.vendor.name} ({e.score})" for e in top]
    themes: dict[str, None] = {}
    for e in top:
        for d in e.drivers:
            for needle, theme in VENDOR_THEMES:
                if needle in d:
                    themes[theme] = None
    drivers = list(themes)
    out = [
        Statement(
            f"Third-party exposure is concentrated in {_join(names)}, driven by {_join(drivers[:3])}.",
            [e.citation for e in top],
        )
    ]
    assessed = data.value("vendors_assessed_pct")
    prior = data.value("vendors_assessed_pct", data.prior)
    out.append(
        Statement(
            f"Critical vendors with a current security assessment rose from {prior:.0f}% to {assessed:.0f}%."
            if assessed > prior
            else f"Critical vendors with a current security assessment stand at {assessed:.0f}%.",
            [metric_citation("vendors_assessed_pct", data.current)],
        )
    )
    return out


def incident_statements(data: TenantData) -> list[Statement]:
    s = incident_summary(data)
    n = len(s.incidents)
    sev12 = s.by_severity["sev1"] + s.by_severity["sev2"]
    text = (
        f"{_count(n, 'security incident').capitalize()} recorded in {quarter_label(s.period)} "
        f"({_count(s.by_severity['sev1'], 'severity-1 event')}, {sev12 - s.by_severity['sev1']} severity-2)"
    )
    if s.customer_impacting:
        text += f"; {_count(len(s.customer_impacting), 'incident')} affected customers"
    else:
        text += "; none affected customers"
    out = [Statement(text + ".", [Citation(i.ref, "incident", i.title) for i in s.incidents])]
    mttd, mttr = data.value("mttd_hours"), data.value("mttr_hours")
    out.append(
        Statement(
            f"Mean time to detect is {mttd:.0f} hours and mean time to contain is {mttr:.0f} hours.",
            [metric_citation("mttd_hours", data.current), metric_citation("mttr_hours", data.current)],
        )
    )
    return out


def investor_statement(data: TenantData) -> Statement:
    readiness = audit_readiness(data)
    avail = data.value("availability_pct")
    s = incident_summary(data)
    impact = (
        "no customer-impacting security incidents"
        if not s.customer_impacting
        else (f"{_count(len(s.customer_impacting), 'customer-impacting incident')}")
    )
    return Statement(
        f"Security posture supports enterprise sales: assurance programs are {readiness.overall.lower()}, "
        f"platform availability was {avail:.2f}%, and the quarter recorded {impact}.",
        [metric_citation("availability_pct", data.current)]
        + [Citation(i.ref, "incident", i.title) for i in s.customer_impacting],
    )


def executive_narrative(data: TenantData) -> list[Statement]:
    """The default multi-paragraph narrative used at the top of most reports."""
    return [
        maturity_headline(data),
        posture_statement(data),
        *risk_statements(data)[:2],
        *audit_statements(data)[:1],
    ]
