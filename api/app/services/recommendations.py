"""Strategic recommendations: transparent rules over the same facts the reports use.

Each recommendation names the decision or investment, why (with citations), an accountable owner and
a horizon. Priorities: P1 = act before the next board meeting, P2 = this half, P3 = plan and track.
"""

from dataclasses import dataclass

from app.ai.narrative import lc_first
from app.services.analytics import (
    Citation,
    TenantData,
    audit_readiness,
    kpi_rows,
    metric_citation,
    risk_trend,
    vendor_exposure,
    vendor_is_current,
)


@dataclass(frozen=True)
class Recommendation:
    priority: str
    title: str
    rationale: str
    owner: str
    horizon: str
    citations: tuple[Citation, ...]


def recommendations(data: TenantData, limit: int = 6) -> list[Recommendation]:
    out: list[Recommendation] = []
    trend = risk_trend(data)

    for v in trend.above_appetite[:2]:
        out.append(
            Recommendation(
                "P1",
                f"Bring {v.risk.ref} {lc_first(v.risk.title)} within appetite",
                f"Residual score {v.score} exceeds the appetite of {v.risk.appetite}. Planned treatment: "
                f"{v.risk.treatment.rstrip('.')}.",
                v.risk.owner,
                "Next 90 days",
                (v.citation,),
            )
        )

    readiness = audit_readiness(data)
    if readiness.overdue_findings or any(f.severity in ("high", "critical") for f in readiness.open_findings):
        blocking = [
            f for f in readiness.open_findings if f.severity in ("high", "critical")
        ] + readiness.overdue_findings
        out.append(
            Recommendation(
                "P1",
                "Close blocking audit findings before the next assurance window",
                f"{len(blocking)} {'finding is' if len(blocking) == 1 else 'findings are'} high severity or overdue: {', '.join(f.ref for f in blocking)}.",
                blocking[0].owner,
                "Next 30 days",
                tuple(Citation(f.ref, "finding", f.title) for f in blocking),
            )
        )
    untested = [c for fw in readiness.frameworks for c in fw.gaps if c.status == "not_tested"]
    if untested:
        out.append(
            Recommendation(
                "P2",
                "Test the remaining in-scope controls",
                f"{len(untested)} {'control has' if len(untested) == 1 else 'controls have'} no test evidence: "
                + ", ".join(f"{c.framework} {c.ref}" for c in untested)
                + ".",
                untested[0].owner,
                "This quarter",
                tuple(Citation(f"{c.framework} {c.ref}", "control", c.title) for c in untested),
            )
        )

    exposures = vendor_exposure(data)
    stale = [e for e in exposures if e.vendor.tier == 1 and not vendor_is_current(e.vendor, data.as_of)]
    if stale:
        out.append(
            Recommendation(
                "P1",
                f"Reassess {stale[0].vendor.name} and require independent assurance",
                f"Highest vendor exposure ({stale[0].score}/100): {', '.join(stale[0].drivers)}.",
                "Head of Procurement",
                "Next 60 days",
                tuple(e.citation for e in stale),
            )
        )
    concentrated = [e for e in exposures if e.vendor.concentration]
    if concentrated:
        out.append(
            Recommendation(
                "P2",
                "Fund exit and continuity plans for concentrated critical vendors",
                "Single points of failure: " + ", ".join(e.vendor.name for e in concentrated) + ".",
                "Chief Operating Officer",
                "Next two quarters",
                tuple(e.citation for e in concentrated),
            )
        )

    if trend.increased:
        v = trend.increased[0]
        out.append(
            Recommendation(
                "P2",
                f"Add {v.risk.category.lower()} risk to the board agenda",
                f"{v.risk.ref} rose from {v.prior_score} to {v.score} this quarter.",
                v.risk.owner,
                "Next board meeting",
                (v.citation,),
            )
        )

    gaps = sorted(
        (r for r in kpi_rows(data) if r.on_target is False and r.target),
        key=lambda r: -abs(r.current - (r.target or 0)) / (r.target or 1),
    )
    for row in gaps[:2]:
        out.append(
            Recommendation(
                "P3",
                f"Close the gap on {lc_first(row.label)}",
                f"Currently {row.display} against a target of {row.target_display}.",
                "Chief Information Security Officer",
                "Next two quarters",
                (metric_citation(row.metric, data.current),),
            )
        )
    rank = {"P1": 0, "P2": 1, "P3": 2}
    return sorted(out, key=lambda r: rank[r.priority])[:limit]
