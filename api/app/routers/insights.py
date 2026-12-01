"""Board-level summary for the workspace, and the evidence registers that citations point to."""

from typing import Any, Literal

from fastapi import APIRouter, HTTPException, status

from app.ai import narrative
from app.ai.engine import get_engine
from app.config import get_settings
from app.deps import DbSession, EvidenceViewer, SummaryViewer
from app.schemas import IndexPoint, SummaryOut
from app.services.analytics import (
    METRICS,
    TenantData,
    audit_readiness,
    index_trend,
    load_tenant_data,
    quarter_label,
    risk_trend,
    security_index,
    top_risks,
    vendor_exposure,
)
from app.services.reports import headline_kpis, statement_out

router = APIRouter(prefix="/api/v1", tags=["insights"])


def tenant_data(db: DbSession, tenant_id: Any) -> TenantData:
    try:
        return load_tenant_data(db, tenant_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc


@router.get("/summary", response_model=SummaryOut)
def summary(principal: SummaryViewer, db: DbSession) -> SummaryOut:
    data = tenant_data(db, principal.tenant_id)
    trend = risk_trend(data)
    exposure = dict(trend.series)
    return SummaryOut(
        tenant_name=data.tenant.name,
        is_sample=data.tenant.is_sample,
        period=data.current,
        period_label=quarter_label(data.current),
        headline=statement_out(narrative.maturity_headline(data)),
        narrative=[statement_out(s) for s in narrative.executive_narrative(data)[1:]],
        kpis=headline_kpis(data).kpis,
        trend=[
            IndexPoint(
                period=r.period,
                label=quarter_label(r.period),
                score=r.score,
                risk_exposure=exposure.get(r.period, 0),
            )
            for r in index_trend(data)
        ],
        dimensions=security_index(data).dimensions,
        audit_status=audit_readiness(data).overall,
        top_risks=[
            {
                "ref": v.risk.ref,
                "title": v.risk.title,
                "score": v.score,
                "prior": v.prior_score,
                "above_appetite": v.above_appetite,
            }
            for v in top_risks(data, 5)
        ],
        top_vendors=[
            {"ref": e.vendor.ref, "name": e.vendor.name, "service": e.vendor.service, "score": e.score}
            for e in vendor_exposure(data)[:5]
        ],
        narrative_engine=get_engine().name,
        llm_configured=get_settings().llm_enabled,
    )


EvidenceKind = Literal["risks", "controls", "findings", "incidents", "vendors", "metrics"]


@router.get("/evidence/{kind}")
def evidence(kind: EvidenceKind, principal: EvidenceViewer, db: DbSession) -> dict[str, Any]:
    """Underlying records that report and assistant citations refer to (tenant-scoped)."""
    data = tenant_data(db, principal.tenant_id)
    rows: list[dict[str, Any]]
    if kind == "risks":
        rows = [
            {
                "ref": v.risk.ref,
                "title": v.risk.title,
                "category": v.risk.category,
                "owner": v.risk.owner,
                "score": v.score,
                "prior_score": v.prior_score,
                "appetite": v.risk.appetite,
                "status": v.risk.status,
                "treatment": v.risk.treatment,
            }
            for v in top_risks(data, 100)
        ]
    elif kind == "controls":
        rows = [
            {
                "ref": f"{c.framework} {c.ref}",
                "framework": c.framework,
                "title": c.title,
                "owner": c.owner,
                "status": c.status,
                "last_tested": c.last_tested,
            }
            for c in data.controls
        ]
    elif kind == "findings":
        overdue = {f.ref for f in audit_readiness(data).overdue_findings}
        rows = [
            {
                "ref": f.ref,
                "framework": f.framework,
                "title": f.title,
                "severity": f.severity,
                "status": f.status,
                "owner": f.owner,
                "due_date": f.due_date,
                "overdue": f.ref in overdue,
            }
            for f in data.findings
        ]
    elif kind == "incidents":
        rows = [
            {
                "ref": i.ref,
                "title": i.title,
                "severity": i.severity,
                "category": i.category,
                "status": i.status,
                "detected_at": i.detected_at,
                "customer_impact": i.customer_impact,
                "summary": i.summary,
            }
            for i in data.incidents
        ]
    elif kind == "vendors":
        rows = [
            {
                "ref": e.vendor.ref,
                "name": e.vendor.name,
                "service": e.vendor.service,
                "tier": e.vendor.tier,
                "data_access": e.vendor.data_access,
                "last_assessed": e.vendor.last_assessed,
                "exposure": e.score,
                "drivers": e.drivers,
            }
            for e in vendor_exposure(data)
        ]
    else:
        rows = [
            {
                "ref": f"{key}@{p}",
                "metric": key,
                "label": METRICS[key].label if key in METRICS else key,
                "period": p,
                "value": data.series[key][p],
            }
            for key in sorted(data.series)
            for p in data.periods
            if p in data.series[key]
        ]
    return {"kind": kind, "count": len(rows), "items": rows}
