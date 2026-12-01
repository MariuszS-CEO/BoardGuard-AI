"""Pydantic request/response models, including the structured report document.

``ReportDocument`` is the single source of truth for a generated report: the web preview, the
PowerPoint deck and the PDF are all rendered from the same stored document.
"""

import uuid
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field

ReportType = Literal[
    "board_report",
    "executive_summary",
    "quarterly_security_review",
    "audit_status",
    "due_diligence",
    "investor_report",
    "strategic_recommendations",
]
Tone = Literal["good", "bad", "neutral"]


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# --------------------------------------------------------------------------- auth


class LoginRequest(BaseModel):
    tenant: str = Field(min_length=1, max_length=64)
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)


class UserOut(ORM):
    id: uuid.UUID
    email: str
    display_name: str
    title: str
    role: str
    is_active: bool


class MeResponse(BaseModel):
    user: UserOut
    tenant_name: str
    tenant_slug: str
    is_sample: bool
    permissions: list[str]


class LoginResponse(MeResponse):
    access_token: str
    token_type: str = "bearer"  # noqa: S105 - OAuth token type, not a secret
    expires_at: datetime


class UserCreate(BaseModel):
    email: EmailStr
    display_name: str = Field(min_length=1, max_length=120)
    title: str = Field(default="", max_length=120)
    role: Literal["admin", "security_lead", "analyst", "executive", "board_member"]
    password: str = Field(min_length=12, max_length=256)


class UserUpdate(BaseModel):
    role: Literal["admin", "security_lead", "analyst", "executive", "board_member"] | None = None
    is_active: bool | None = None


class AuditLogOut(ORM):
    id: uuid.UUID
    user_id: uuid.UUID | None
    action: str
    entity: str
    entity_id: str | None
    detail: dict[str, Any]
    created_at: datetime


# --------------------------------------------------------------------------- report document


class CitationOut(BaseModel):
    ref: str
    kind: str
    label: str


class StatementOut(BaseModel):
    text: str
    citations: list[CitationOut] = []


class KpiItem(BaseModel):
    label: str
    value: str
    caption: str = ""
    tone: Tone = "neutral"


class ChartSeries(BaseModel):
    name: str
    values: list[float]


class RecommendationOut(BaseModel):
    priority: str
    title: str
    rationale: str
    owner: str
    horizon: str
    citations: list[CitationOut] = []


class Section(BaseModel):
    kind: Literal["kpis", "narrative", "bullets", "table", "chart", "recommendations"]
    heading: str
    subheading: str = ""
    kpis: list[KpiItem] = []
    statements: list[StatementOut] = []
    columns: list[str] = []
    rows: list[list[str]] = []
    chart_type: Literal["line", "bar"] | None = None
    categories: list[str] = []
    series: list[ChartSeries] = []
    unit: str = ""
    recommendations: list[RecommendationOut] = []


class ReportDocument(BaseModel):
    report_type: ReportType
    title: str
    subtitle: str
    tenant_name: str
    is_sample: bool
    period: str
    period_label: str
    audience: str
    generated_at: datetime
    as_of: date
    narrative_engine: str
    headline: StatementOut
    sections: list[Section]
    disclaimer: str


class ReportTypeOut(BaseModel):
    key: ReportType
    title: str
    description: str
    audience: str


class GenerateRequest(BaseModel):
    report_type: ReportType
    use_llm: bool = Field(
        default=True, description="Use the configured LLM to polish narrative if one is set"
    )


class ReportSummary(ORM):
    id: uuid.UUID
    report_type: str
    title: str
    period: str
    narrative_engine: str
    created_at: datetime
    created_by_name: str | None = None


class ReportOut(ReportSummary):
    document: ReportDocument


# --------------------------------------------------------------------------- insights and assistant


class IndexPoint(BaseModel):
    period: str
    label: str
    score: float
    risk_exposure: float


class SummaryOut(BaseModel):
    tenant_name: str
    is_sample: bool
    period: str
    period_label: str
    headline: StatementOut
    narrative: list[StatementOut]
    kpis: list[KpiItem]
    trend: list[IndexPoint]
    dimensions: dict[str, float]
    audit_status: str
    top_risks: list[dict[str, Any]]
    top_vendors: list[dict[str, Any]]
    narrative_engine: str
    llm_configured: bool


class AskRequest(BaseModel):
    question: str = Field(min_length=2, max_length=500)
    use_llm: bool = True


class AskResponse(BaseModel):
    question: str
    intent: str
    answer: str
    bullets: list[str]
    citations: list[CitationOut]
    table: dict[str, Any] | None = None
    engine: str
    follow_ups: list[str]
