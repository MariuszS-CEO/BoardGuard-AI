"""Report catalog, generation, history, preview and PowerPoint / PDF download."""

import re
import uuid
from typing import Literal

from fastapi import APIRouter, Response, status
from sqlalchemy import select

from app.ai.engine import NarrativeEngine, get_engine
from app.deps import DbSession, ReportGenerator, ReportViewer, get_scoped, record_audit
from app.models import Report, User
from app.routers.insights import tenant_data
from app.schemas import GenerateRequest, ReportDocument, ReportOut, ReportSummary, ReportTypeOut
from app.services.render_pdf import render_pdf
from app.services.render_pptx import render_pptx
from app.services.reports import SPECS, build_report

router = APIRouter(prefix="/api/v1", tags=["reports"])
MEDIA = {
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "pdf": "application/pdf",
}


@router.get("/report-types", response_model=list[ReportTypeOut])
def report_types(_: ReportViewer) -> list[ReportTypeOut]:
    return [
        ReportTypeOut(key=s.key, title=s.title, description=s.description, audience=s.audience_label)
        for s in SPECS.values()
    ]


@router.post("/reports", response_model=ReportOut, status_code=status.HTTP_201_CREATED)
def generate(body: GenerateRequest, principal: ReportGenerator, db: DbSession) -> ReportOut:
    data = tenant_data(db, principal.tenant_id)
    engine = get_engine() if body.use_llm else NarrativeEngine(None)
    doc = build_report(data, body.report_type, engine)
    report = Report(
        tenant_id=principal.tenant_id,
        report_type=doc.report_type,
        title=f"{doc.title}, {doc.period_label}",
        period=doc.period,
        narrative_engine=doc.narrative_engine,
        document=doc.model_dump(mode="json"),
        created_by=principal.user.id,
    )
    db.add(report)
    db.flush()
    record_audit(
        db,
        principal,
        "report.generated",
        "report",
        str(report.id),
        {"type": doc.report_type, "engine": doc.narrative_engine},
    )
    db.commit()
    return _out(report, principal.user.display_name)


@router.get("/reports", response_model=list[ReportSummary])
def history(principal: ReportViewer, db: DbSession, limit: int = 50) -> list[ReportSummary]:
    rows = db.execute(
        select(Report, User.display_name)
        .outerjoin(User, User.id == Report.created_by)
        .where(Report.tenant_id == principal.tenant_id)
        .order_by(Report.created_at.desc())
        .limit(min(max(limit, 1), 200))
    ).all()
    out = []
    for report, name in rows:
        item = ReportSummary.model_validate(report)
        item.created_by_name = name
        out.append(item)
    return out


@router.get("/reports/{report_id}", response_model=ReportOut)
def get_report(report_id: uuid.UUID, principal: ReportViewer, db: DbSession) -> ReportOut:
    report = get_scoped(db, Report, report_id, principal.tenant_id)
    author = db.get(User, report.created_by) if report.created_by else None
    return _out(report, author.display_name if author else None)


@router.get(
    "/reports/{report_id}/download",
    responses={200: {"content": {MEDIA["pptx"]: {}, MEDIA["pdf"]: {}}}},
    response_class=Response,
)
def download(
    report_id: uuid.UUID, principal: ReportViewer, db: DbSession, format: Literal["pptx", "pdf"] = "pptx"
) -> Response:
    """Render the stored report document. Preview, deck and PDF always show the same content."""
    report = get_scoped(db, Report, report_id, principal.tenant_id)
    doc = ReportDocument.model_validate(report.document)
    payload = render_pptx(doc) if format == "pptx" else render_pdf(doc)
    record_audit(db, principal, "report.downloaded", "report", str(report.id), {"format": format})
    db.commit()
    slug = re.sub(r"[^a-z0-9]+", "-", f"{doc.tenant_name}-{doc.report_type}-{doc.period}".lower()).strip("-")
    return Response(
        content=payload,
        media_type=MEDIA[format],
        headers={"Content-Disposition": f'attachment; filename="{slug}.{format}"'},
    )


def _out(report: Report, author: str | None) -> ReportOut:
    return ReportOut(
        id=report.id,
        report_type=report.report_type,
        title=report.title,
        period=report.period,
        narrative_engine=report.narrative_engine,
        created_at=report.created_at,
        created_by_name=author,
        document=ReportDocument.model_validate(report.document),
    )
