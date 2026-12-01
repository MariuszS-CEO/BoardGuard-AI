"""Report assembly: one structured ``ReportDocument`` per report type, built from analytics facts.

The seven report types share section builders so figures are identical across the board report,
investor update and due-diligence pack. Narrative sections pass through the narrative engine (local by
default, optional LLM rephrasing), and every statement keeps its citations.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from app.ai import narrative
from app.ai.engine import LOCAL_ENGINE, NarrativeEngine
from app.ai.narrative import Statement
from app.schemas import (
    ChartSeries,
    CitationOut,
    KpiItem,
    RecommendationOut,
    ReportDocument,
    ReportType,
    Section,
    StatementOut,
    Tone,
)
from app.services.analytics import (
    DIMENSIONS,
    METRICS,
    Citation,
    TenantData,
    audit_readiness,
    incident_summary,
    kpi_rows,
    quarter_label,
    risk_trend,
    security_index,
    top_risks,
    vendor_exposure,
)
from app.services.recommendations import Recommendation, recommendations

BASE_DISCLAIMER = (
    "Prepared by BoardGuard AI from {tenant} internal management data as of {as_of}. Scores, readiness "
    "levels and narratives are internal metrics calculated from that data. They are not an audit opinion, "
    "a certification, an external security rating, legal advice or investment advice."
)
SAMPLE_NOTE = " {tenant} is a fictional sample organization; all figures are illustrative."


@dataclass(frozen=True)
class ReportSpec:
    key: ReportType
    title: str
    description: str
    audience: str  # key into prompts.toml [audiences]
    audience_label: str
    build: Callable[[TenantData], list[Section]]
    extra_disclaimer: str = ""


# --------------------------------------------------------------------------- helpers


def _cite(c: Citation) -> CitationOut:
    return CitationOut(ref=c.ref, kind=c.kind, label=c.label)


def statement_out(s: Statement) -> StatementOut:
    return StatementOut(text=s.text, citations=[_cite(c) for c in s.citations])


def _rec(r: Recommendation) -> RecommendationOut:
    return RecommendationOut(
        priority=r.priority,
        title=r.title,
        rationale=r.rationale,
        owner=r.owner,
        horizon=r.horizon,
        citations=[_cite(c) for c in r.citations],
    )


def _tone(improved: bool | None) -> Tone:
    return "neutral" if improved is None else "good" if improved else "bad"


def _signed(value: float, decimals: int = 1) -> str:
    return f"{value:+.{decimals}f}"


# --------------------------------------------------------------------------- shared sections


def headline_kpis(data: TenantData) -> Section:
    idx, prior = security_index(data), security_index(data, data.prior)
    trend = risk_trend(data)
    readiness = audit_readiness(data)
    incidents = incident_summary(data)
    mat, mat_p = data.value("maturity_score"), data.value("maturity_score", data.prior)
    pq = quarter_label(data.prior)
    return Section(
        kind="kpis",
        heading="Headline indicators",
        subheading=f"{quarter_label(data.current)} versus {pq}",
        kpis=[
            KpiItem(
                label="Board Security Index",
                value=f"{idx.score:.1f}",
                caption=f"{_signed(idx.score - prior.score)} vs {pq}",
                tone=_tone(idx.score > prior.score if idx.score != prior.score else None),
            ),
            KpiItem(
                label="Program maturity",
                value=f"{mat:.1f} / 5",
                caption=f"{_signed(mat - mat_p)} vs {pq}",
                tone=_tone(mat > mat_p if mat != mat_p else None),
            ),
            KpiItem(
                label="Residual risk exposure",
                value=f"{trend.current:.0f}",
                caption=f"{_signed(trend.qoq_pct, 0)}% quarter over quarter",
                tone=_tone(trend.current < trend.prior if trend.current != trend.prior else None),
            ),
            KpiItem(
                label="Audit readiness",
                value=f"{readiness.score:.0f}%",
                caption=readiness.overall,
                tone="good" if readiness.overall == "Audit ready" else "neutral",
            ),
            KpiItem(
                label="Customer-impacting incidents",
                value=str(len(incidents.customer_impacting)),
                caption=f"{len(incidents.incidents)} incidents this quarter",
                tone="good" if not incidents.customer_impacting else "bad",
            ),
        ],
    )


def index_trend_chart(data: TenantData) -> Section:
    return Section(
        kind="chart",
        heading="Board Security Index trend",
        subheading="Weighted 0-100 composite of seven program dimensions",
        chart_type="line",
        categories=[quarter_label(p) for p in data.periods],
        series=[
            ChartSeries(
                name="Board Security Index", values=[security_index(data, p).score for p in data.periods]
            )
        ],
    )


def risk_exposure_chart(data: TenantData) -> Section:
    t = risk_trend(data)
    return Section(
        kind="chart",
        heading="Residual risk exposure over time",
        subheading="Sum of likelihood x impact across open and monitored risks (lower is better)",
        chart_type="bar",
        categories=[quarter_label(p) for p, _ in t.series],
        series=[ChartSeries(name="Residual risk exposure", values=[v for _, v in t.series])],
    )


def top_risks_table(data: TenantData, n: int = 6) -> Section:
    rows = []
    for v in top_risks(data, n):
        move = "up" if v.delta > 0 else "down" if v.delta < 0 else "flat"
        rows.append(
            [
                v.risk.ref,
                v.risk.title,
                v.risk.category,
                f"{v.score} ({move} from {v.prior_score})",
                "Above" if v.above_appetite else "Within",
                v.risk.owner,
            ]
        )
    return Section(
        kind="table",
        heading="Top residual risks",
        subheading="Residual score = likelihood x impact (1-25), compared with the prior quarter",
        columns=["Ref", "Risk", "Category", "Score", "Appetite", "Owner"],
        rows=rows,
    )


def audit_table(data: TenantData) -> Section:
    r = audit_readiness(data)
    return Section(
        kind="table",
        heading="Audit readiness by framework",
        subheading="Effectiveness = (effective + half of partially effective) / in-scope controls",
        columns=[
            "Framework",
            "Status",
            "Effectiveness",
            "Effective",
            "Partial",
            "Not tested",
            "Open findings",
            "Overdue",
        ],
        rows=[
            [
                fw.framework,
                fw.status,
                f"{fw.score:.0f}%",
                str(fw.effective),
                str(fw.partial),
                str(fw.not_tested),
                str(len(fw.open_findings)),
                str(len(fw.overdue_findings)),
            ]
            for fw in r.frameworks
        ],
    )


def findings_table(data: TenantData) -> Section:
    r = audit_readiness(data)
    return Section(
        kind="table",
        heading="Open audit findings",
        columns=["Ref", "Framework", "Finding", "Severity", "Status", "Due", "Owner"],
        rows=[
            [
                f.ref,
                f.framework,
                f.title,
                f.severity.title(),
                f.status.title() + (" (overdue)" if f in r.overdue_findings else ""),
                f.due_date.isoformat(),
                f.owner,
            ]
            for f in r.open_findings
        ],
    )


def control_gaps_table(data: TenantData) -> Section:
    r = audit_readiness(data)
    return Section(
        kind="table",
        heading="Controls not yet fully effective",
        columns=["Framework", "Control", "Description", "Status", "Owner"],
        rows=[
            [c.framework, c.ref, c.title, c.status.replace("_", " ").capitalize(), c.owner]
            for fw in r.frameworks
            for c in fw.gaps
        ],
    )


def vendor_table(data: TenantData, n: int = 6) -> Section:
    return Section(
        kind="table",
        heading="Third-party exposure",
        subheading="Exposure 0-100 from tier, data access, findings, assessment age, assurance and concentration",
        columns=["Ref", "Vendor", "Service", "Tier", "Exposure", "Drivers"],
        rows=[
            [
                e.vendor.ref,
                e.vendor.name,
                e.vendor.service,
                str(e.vendor.tier),
                str(e.score),
                ", ".join(e.drivers[2:]) or "none",
            ]
            for e in vendor_exposure(data)[:n]
        ],
    )


def incident_table(data: TenantData, *, all_history: bool = False) -> Section:
    items = data.incidents if all_history else incident_summary(data).incidents
    return Section(
        kind="table",
        heading="Security incident history" if all_history else f"Incidents in {quarter_label(data.current)}",
        columns=["Ref", "Detected", "Severity", "Category", "Status", "Customer impact", "Summary"],
        rows=[
            [
                i.ref,
                i.detected_at.date().isoformat(),
                i.severity.upper(),
                i.category,
                i.status.title(),
                "Yes" if i.customer_impact else "No",
                i.summary,
            ]
            for i in items
        ],
    )


def kpi_table(data: TenantData, metrics: tuple[str, ...] | None = None) -> Section:
    rows = []
    for r in kpi_rows(data):
        if metrics and r.metric not in metrics:
            continue
        status = "On target" if r.on_target else "Below target" if r.on_target is False else "Tracked"
        trend = "Improved" if r.improved else "Worsened" if r.improved is False else "Unchanged"
        rows.append([r.label, r.prior_display, r.display, r.target_display, trend, status])
    return Section(
        kind="table",
        heading="Key performance indicators",
        subheading=f"{quarter_label(data.prior)} compared with {quarter_label(data.current)}",
        columns=[
            "Indicator",
            quarter_label(data.prior),
            quarter_label(data.current),
            "Target",
            "Trend",
            "Status",
        ],
        rows=rows,
    )


def dimension_chart(data: TenantData) -> Section:
    now, before = security_index(data), security_index(data, data.prior)
    return Section(
        kind="chart",
        heading="Program dimensions",
        subheading="Dimension scores 0-100 that make up the Board Security Index",
        chart_type="bar",
        categories=[d.label for d in DIMENSIONS],
        series=[
            ChartSeries(
                name=quarter_label(data.prior), values=[before.dimensions[d.key] for d in DIMENSIONS]
            ),
            ChartSeries(name=quarter_label(data.current), values=[now.dimensions[d.key] for d in DIMENSIONS]),
        ],
    )


def metric_chart(
    data: TenantData, heading: str, metrics: tuple[str, ...], chart_type: str = "line"
) -> Section:
    return Section(
        kind="chart",
        heading=heading,
        subheading=", ".join(METRICS[m].label for m in metrics),
        chart_type="bar" if chart_type == "bar" else "line",
        categories=[quarter_label(p) for p in data.periods],
        series=[
            ChartSeries(name=METRICS[m].label, values=[data.value(m, p) for p in data.periods])
            for m in metrics
        ],
    )


def narrative_section(heading: str, statements: list[Statement], kind: str = "narrative") -> Section:
    return Section(
        kind="bullets" if kind == "bullets" else "narrative",
        heading=heading,
        statements=[statement_out(s) for s in statements],
    )


def with_statements(section: Section, statements: list[Statement], heading: str | None = None) -> Section:
    """Put short commentary above a table (one slide / one block instead of two)."""
    section.statements = [statement_out(s) for s in statements]
    if heading:
        section.subheading = f"{section.heading}. {section.subheading}".rstrip(". ")
        section.heading = heading
    return section


def recs_section(data: TenantData, heading: str = "Strategic recommendations", limit: int = 6) -> Section:
    return Section(
        kind="recommendations",
        heading=heading,
        subheading="P1 before the next board meeting · P2 this half · P3 plan and track",
        recommendations=[_rec(r) for r in recommendations(data, limit)],
    )


def board_asks(data: TenantData) -> Section:
    p1 = [r for r in recommendations(data, 8) if r.priority == "P1"]
    return narrative_section(
        "Decisions and support requested from the board",
        [
            Statement(f"Endorse: {r.title} (owner: {r.owner}, {r.horizon.lower()}).", list(r.citations))
            for r in p1
        ],
        "bullets",
    )


# --------------------------------------------------------------------------- report types


def _board(data: TenantData) -> list[Section]:
    return [
        headline_kpis(data),
        narrative_section("Executive summary", narrative.executive_narrative(data)),
        index_trend_chart(data),
        top_risks_table(data),
        narrative_section("Risk movement", narrative.risk_statements(data), "bullets"),
        with_statements(audit_table(data), narrative.audit_statements(data), "Audit and compliance"),
        with_statements(vendor_table(data, 5), narrative.vendor_statements(data), "Third-party risk"),
        narrative_section("Incidents and operations", narrative.incident_statements(data), "bullets"),
        recs_section(data),
        board_asks(data),
    ]


def _executive(data: TenantData) -> list[Section]:
    return [
        headline_kpis(data),
        narrative_section(
            "Summary",
            [
                narrative.maturity_headline(data),
                narrative.posture_statement(data),
                *narrative.kpi_highlights(data),
            ],
        ),
        narrative_section(
            "Where risk sits",
            narrative.risk_statements(data)[1:] + narrative.vendor_statements(data)[:1],
            "bullets",
        ),
        recs_section(data, "Priorities for leadership", 3),
    ]


def _qsr(data: TenantData) -> list[Section]:
    return [
        headline_kpis(data),
        narrative_section(
            "Quarter in review", [narrative.maturity_headline(data), *narrative.kpi_highlights(data, 4)]
        ),
        kpi_table(data),
        dimension_chart(data),
        metric_chart(data, "Vulnerability management", ("critical_vulns_open", "vuln_mttr_days"), "bar"),
        metric_chart(data, "Detection and response", ("mttd_hours", "mttr_hours")),
        narrative_section("Incidents", narrative.incident_statements(data), "bullets"),
        incident_table(data),
        risk_exposure_chart(data),
        top_risks_table(data),
        recs_section(data, "Next-quarter priorities"),
    ]


def _audit(data: TenantData) -> list[Section]:
    r = audit_readiness(data)
    kpis = [
        KpiItem(
            label=fw.framework,
            value=f"{fw.score:.0f}%",
            caption=fw.status,
            tone="good" if fw.status == "Audit ready" else "neutral",
        )
        for fw in r.frameworks
    ] + [
        KpiItem(label="Open findings", value=str(len(r.open_findings)), caption="Across all frameworks"),
        KpiItem(
            label="Overdue findings",
            value=str(len(r.overdue_findings)),
            caption="Past agreed due date",
            tone="bad" if r.overdue_findings else "good",
        ),
    ]
    audit_recs = [
        rec
        for rec in recommendations(data, 10)
        if any(c.kind in ("finding", "control") for c in rec.citations)
    ]
    return [
        Section(kind="kpis", heading="Readiness at a glance", subheading=f"Overall: {r.overall}", kpis=kpis),
        narrative_section("Readiness assessment", narrative.audit_statements(data)),
        audit_table(data),
        findings_table(data),
        control_gaps_table(data),
        Section(
            kind="recommendations",
            heading="Actions before fieldwork",
            recommendations=[_rec(x) for x in audit_recs],
        ),
    ]


def _diligence(data: TenantData) -> list[Section]:
    above = risk_trend(data).above_appetite
    return [
        headline_kpis(data),
        narrative_section(
            "Security program overview",
            [
                narrative.maturity_headline(data),
                narrative.posture_statement(data),
                narrative.investor_statement(data),
            ],
        ),
        audit_table(data),
        kpi_table(
            data,
            (
                "mfa_coverage_pct",
                "edr_coverage_pct",
                "patch_sla_pct",
                "backup_restore_success_pct",
                "availability_pct",
                "vendors_assessed_pct",
            ),
        ),
        incident_table(data, all_history=True),
        vendor_table(data),
        narrative_section(
            "Known gaps disclosed",
            [
                Statement(
                    f"{v.risk.ref} {v.risk.title}: residual {v.score} against appetite {v.risk.appetite}; "
                    f"treatment: {v.risk.treatment.rstrip('.')}.",
                    [v.citation],
                )
                for v in above
            ]
            + [
                Statement(
                    f"{f.ref} ({f.framework}, {f.severity}): {f.title}.",
                    [Citation(f.ref, "finding", f.title)],
                )
                for f in audit_readiness(data).open_findings
            ],
            "bullets",
        ),
    ]


def _investor(data: TenantData) -> list[Section]:
    idx = security_index(data)
    readiness = audit_readiness(data)
    incidents = incident_summary(data)
    first = security_index(data, data.periods[0])
    return [
        Section(
            kind="kpis",
            heading="Security at a glance",
            subheading=f"{quarter_label(data.current)} investor update",
            kpis=[
                KpiItem(
                    label="Board Security Index",
                    value=f"{idx.score:.1f}",
                    caption=f"{_signed(idx.score - first.score)} since {quarter_label(data.periods[0])}",
                    tone="good" if idx.score > first.score else "bad",
                ),
                KpiItem(
                    label="Program maturity",
                    value=f"{data.value('maturity_score'):.1f} / 5",
                    caption="NIST CSF 2.0 aligned",
                ),
                KpiItem(
                    label="Platform availability",
                    value=f"{data.value('availability_pct'):.2f}%",
                    caption="Customer platform, quarter",
                    tone="good",
                ),
                KpiItem(
                    label="Customer-impacting incidents",
                    value=str(len(incidents.customer_impacting)),
                    caption="This quarter",
                    tone="good" if not incidents.customer_impacting else "neutral",
                ),
                KpiItem(
                    label="Assurance readiness", value=f"{readiness.score:.0f}%", caption=readiness.overall
                ),
            ],
        ),
        narrative_section(
            "Security as a growth enabler",
            [
                narrative.investor_statement(data),
                narrative.maturity_headline(data),
                narrative.posture_statement(data),
            ],
        ),
        index_trend_chart(data),
        metric_chart(data, "Program maturity over time", ("maturity_score",)),
        narrative_section(
            "Material risks under active management",
            [
                Statement(
                    f"{v.risk.title} ({v.risk.category.lower()}), owned by the {v.risk.owner}.", [v.citation]
                )
                for v in top_risks(data, 3)
            ],
            "bullets",
        ),
        narrative_section(
            "Strategic priorities",
            [Statement(f"{r.title}.", list(r.citations)) for r in recommendations(data, 4)],
            "bullets",
        ),
    ]


def _strategy(data: TenantData) -> list[Section]:
    now = security_index(data)
    return [
        narrative_section(
            "Strategic context", [narrative.maturity_headline(data), *narrative.risk_statements(data)[:2]]
        ),
        recs_section(data, "Recommendations", 8),
        Section(
            kind="chart",
            heading="Gap to target by dimension",
            subheading="Points needed to reach 100 on each Board Security Index dimension",
            chart_type="bar",
            categories=[d.label for d in DIMENSIONS],
            series=[
                ChartSeries(
                    name="Gap to 100", values=[round(100 - now.dimensions[d.key], 1) for d in DIMENSIONS]
                )
            ],
        ),
        top_risks_table(data),
    ]


SPECS: dict[str, ReportSpec] = {
    s.key: s
    for s in (
        ReportSpec(
            "board_report",
            "Board Cybersecurity Report",
            "Full quarterly board deck: posture, risk, audit, vendors, incidents and decisions requested.",
            "board",
            "Board of directors",
            _board,
        ),
        ReportSpec(
            "executive_summary",
            "Executive Security Summary",
            "Two-minute read for the leadership team: headline, movement and top priorities.",
            "executive",
            "Executive leadership",
            _executive,
        ),
        ReportSpec(
            "quarterly_security_review",
            "Quarterly Security Review",
            "Operational KPIs against targets, dimension scores, vulnerability and detection trends.",
            "executive",
            "Security and risk committee",
            _qsr,
        ),
        ReportSpec(
            "audit_status",
            "Audit Status Report",
            "SOC 2 and ISO 27001 readiness, open and overdue findings, control gaps and actions.",
            "auditor",
            "Audit committee and assurance teams",
            _audit,
            " Readiness is a management self-assessment.",
        ),
        ReportSpec(
            "due_diligence",
            "Security Due Diligence Pack",
            "Program overview, assurance status, incident history, third parties and disclosed gaps.",
            "diligence",
            "Acquirers and enterprise customers",
            _diligence,
            " Prepared to support diligence conversations; it does not replace a buyer's own assessment.",
        ),
        ReportSpec(
            "investor_report",
            "Investor Security Update",
            "Security as a growth enabler: trajectory, resilience, assurance and priorities.",
            "investor",
            "Investors",
            _investor,
            " Nothing in this update is an offer of securities or investment advice.",
        ),
        ReportSpec(
            "strategic_recommendations",
            "Strategic Security Recommendations",
            "Prioritized decisions and investments with owners, horizons and evidence.",
            "board",
            "Board and executive leadership",
            _strategy,
        ),
    )
}


def build_report(data: TenantData, report_type: str, engine: NarrativeEngine | None = None) -> ReportDocument:
    spec = SPECS[report_type]
    sections = spec.build(data)
    headline = narrative.maturity_headline(data)
    engine_used = LOCAL_ENGINE
    if engine is not None and engine.chat_model is not None:
        # Rewrite headline and narrative statements in one batch, preserving citations per statement.
        targets = [s for s in sections if s.statements]
        flat = [headline] + [
            Statement(st.text, [Citation(c.ref, c.kind, c.label) for c in st.citations])
            for s in targets
            for st in s.statements
        ]
        rewritten, engine_used = engine.rewrite(flat, tenant=data.tenant.name, audience=spec.audience)
        headline, rest = rewritten[0], rewritten[1:]
        for s in targets:
            n = len(s.statements)
            s.statements, rest = [statement_out(x) for x in rest[:n]], rest[n:]
    disclaimer = (
        BASE_DISCLAIMER.format(tenant=data.tenant.name, as_of=data.as_of.isoformat()) + spec.extra_disclaimer
    )
    if data.tenant.is_sample:
        disclaimer += SAMPLE_NOTE.format(tenant=data.tenant.name)
    return ReportDocument(
        report_type=spec.key,
        title=spec.title,
        subtitle=f"{data.tenant.name} · {quarter_label(data.current)}",
        tenant_name=data.tenant.name,
        is_sample=data.tenant.is_sample,
        period=data.current,
        period_label=quarter_label(data.current),
        audience=spec.audience_label,
        generated_at=datetime.now(UTC).replace(microsecond=0),
        as_of=data.as_of,
        narrative_engine=engine_used,
        headline=statement_out(headline),
        sections=sections,
        disclaimer=disclaimer,
    )
