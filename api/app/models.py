"""SQLAlchemy ORM models. Every business table carries ``tenant_id`` and is always queried through it.

Source data (metrics, risks, controls, findings, incidents, vendors) is what a customer syncs from its
GRC, SIEM, vulnerability and ticketing tools. Generated reports store their structured model, so the
PowerPoint and PDF files are rendered from exactly the same content the user previewed.
"""

import uuid
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


def utcnow() -> datetime:
    return datetime.now(UTC)


def _id() -> Mapped[uuid.UUID]:
    return mapped_column(Uuid, primary_key=True, default=uuid.uuid4)


def _tenant() -> Mapped[uuid.UUID]:
    return mapped_column(Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), index=True)


class Tenant(Base):
    __tablename__ = "tenants"
    id: Mapped[uuid.UUID] = _id()
    slug: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    industry: Mapped[str] = mapped_column(String(120), default="")
    is_sample: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        UniqueConstraint("tenant_id", "email"),
        CheckConstraint(
            "role IN ('admin','security_lead','analyst','executive','board_member')", name="role"
        ),
    )
    id: Mapped[uuid.UUID] = _id()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    email: Mapped[str] = mapped_column(String(254))
    display_name: Mapped[str] = mapped_column(String(120))
    title: Mapped[str] = mapped_column(String(120), default="")
    role: Mapped[str] = mapped_column(String(32))
    password_hash: Mapped[str] = mapped_column(String(100))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    failed_logins: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ApiToken(Base):
    __tablename__ = "api_tokens"
    id: Mapped[uuid.UUID] = _id()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class MetricSnapshot(Base):
    """One value of one KPI for one quarter, e.g. ``patch_sla_pct`` for 2026-Q3."""

    __tablename__ = "metric_snapshots"
    __table_args__ = (UniqueConstraint("tenant_id", "metric", "period"),)
    id: Mapped[uuid.UUID] = _id()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    metric: Mapped[str] = mapped_column(String(64))
    period: Mapped[str] = mapped_column(String(7))  # "2026-Q3"
    period_end: Mapped[date] = mapped_column(Date)
    value: Mapped[float] = mapped_column(Float)
    source: Mapped[str] = mapped_column(String(80), default="manual")


class Risk(Base):
    __tablename__ = "risks"
    __table_args__ = (
        UniqueConstraint("tenant_id", "ref"),
        CheckConstraint(
            "likelihood BETWEEN 1 AND 5 AND impact BETWEEN 1 AND 5 "
            "AND prior_likelihood BETWEEN 1 AND 5 AND prior_impact BETWEEN 1 AND 5",
            name="scales",
        ),
        CheckConstraint("status IN ('open','monitoring','closed')", name="status"),
    )
    id: Mapped[uuid.UUID] = _id()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    ref: Mapped[str] = mapped_column(String(16))
    title: Mapped[str] = mapped_column(String(240))
    category: Mapped[str] = mapped_column(String(64))
    owner: Mapped[str] = mapped_column(String(120))
    likelihood: Mapped[int] = mapped_column(Integer)  # residual, current quarter
    impact: Mapped[int] = mapped_column(Integer)
    prior_likelihood: Mapped[int] = mapped_column(Integer)  # residual, previous quarter
    prior_impact: Mapped[int] = mapped_column(Integer)
    appetite: Mapped[int] = mapped_column(Integer, default=9)  # max acceptable residual score
    treatment: Mapped[str] = mapped_column(String(240), default="")
    status: Mapped[str] = mapped_column(String(16), default="open")
    due_date: Mapped[date | None] = mapped_column(Date)


class Control(Base):
    __tablename__ = "controls"
    __table_args__ = (
        UniqueConstraint("tenant_id", "framework", "ref"),
        CheckConstraint(
            "status IN ('effective','partially_effective','ineffective','not_tested')", name="status"
        ),
    )
    id: Mapped[uuid.UUID] = _id()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    framework: Mapped[str] = mapped_column(String(32))
    ref: Mapped[str] = mapped_column(String(32))
    title: Mapped[str] = mapped_column(String(240))
    owner: Mapped[str] = mapped_column(String(120))
    status: Mapped[str] = mapped_column(String(24))
    last_tested: Mapped[date | None] = mapped_column(Date)


class AuditFinding(Base):
    __tablename__ = "audit_findings"
    __table_args__ = (
        UniqueConstraint("tenant_id", "ref"),
        CheckConstraint("severity IN ('low','medium','high','critical')", name="severity"),
        CheckConstraint("status IN ('open','remediating','closed')", name="status"),
    )
    id: Mapped[uuid.UUID] = _id()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    ref: Mapped[str] = mapped_column(String(16))
    framework: Mapped[str] = mapped_column(String(32))
    title: Mapped[str] = mapped_column(String(240))
    severity: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(16))
    owner: Mapped[str] = mapped_column(String(120))
    due_date: Mapped[date] = mapped_column(Date)


class Incident(Base):
    __tablename__ = "incidents"
    __table_args__ = (
        UniqueConstraint("tenant_id", "ref"),
        CheckConstraint("severity IN ('sev1','sev2','sev3','sev4')", name="severity"),
        CheckConstraint("status IN ('open','contained','resolved')", name="status"),
    )
    id: Mapped[uuid.UUID] = _id()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    ref: Mapped[str] = mapped_column(String(16))
    title: Mapped[str] = mapped_column(String(240))
    severity: Mapped[str] = mapped_column(String(8))
    category: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16))
    detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    customer_impact: Mapped[bool] = mapped_column(Boolean, default=False)
    summary: Mapped[str] = mapped_column(Text, default="")


class Vendor(Base):
    __tablename__ = "vendors"
    __table_args__ = (
        UniqueConstraint("tenant_id", "name"),
        CheckConstraint("tier BETWEEN 1 AND 3", name="tier"),
        CheckConstraint("data_access IN ('none','internal','confidential','restricted')", name="data_access"),
    )
    id: Mapped[uuid.UUID] = _id()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    ref: Mapped[str] = mapped_column(String(16))
    name: Mapped[str] = mapped_column(String(160))
    service: Mapped[str] = mapped_column(String(160))
    tier: Mapped[int] = mapped_column(Integer)  # 1 = critical
    data_access: Mapped[str] = mapped_column(String(16))
    last_assessed: Mapped[date | None] = mapped_column(Date)
    open_findings: Mapped[int] = mapped_column(Integer, default=0)
    has_soc2_report: Mapped[bool] = mapped_column(Boolean, default=False)
    concentration: Mapped[bool] = mapped_column(Boolean, default=False)  # single point of failure


class Report(Base):
    __tablename__ = "reports"
    __table_args__ = (
        CheckConstraint(
            "report_type IN ('board_report','executive_summary','quarterly_security_review',"
            "'audit_status','due_diligence','investor_report','strategic_recommendations')",
            name="report_type",
        ),
    )
    id: Mapped[uuid.UUID] = _id()
    tenant_id: Mapped[uuid.UUID] = _tenant()
    report_type: Mapped[str] = mapped_column(String(40))
    title: Mapped[str] = mapped_column(String(240))
    period: Mapped[str] = mapped_column(String(7))
    narrative_engine: Mapped[str] = mapped_column(String(40))
    document: Mapped[dict[str, Any]] = mapped_column(JSON)
    created_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class AuditLog(Base):
    __tablename__ = "audit_log"
    id: Mapped[uuid.UUID] = _id()
    tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), index=True
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"))
    action: Mapped[str] = mapped_column(String(64))
    entity: Mapped[str] = mapped_column(String(64))
    entity_id: Mapped[str | None] = mapped_column(String(64))
    detail: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    ip_address: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
