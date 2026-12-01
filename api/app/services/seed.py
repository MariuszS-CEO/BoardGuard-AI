"""Loads the fictional sample tenant (Brightpath Cloud) used by demos, screenshots, examples and tests.

Dates are stored relative to the load date, so the sample always shows the current quarter plus five
quarters of history. Nothing in the sample refers to a real organization, vendor or person.
"""

import json
from datetime import UTC, date, datetime, time, timedelta
from importlib import resources
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.db import Base
from app.models import (
    ApiToken,
    AuditFinding,
    AuditLog,
    Control,
    Incident,
    MetricSnapshot,
    Report,
    Risk,
    Tenant,
    User,
    Vendor,
)
from app.security import hash_password
from app.services.analytics import STALE_AFTER_DAYS, quarter_end, quarter_of, quarters_back

TENANT_TABLES: tuple[type[Base], ...] = (
    AuditLog,
    Report,
    ApiToken,
    User,
    MetricSnapshot,
    Risk,
    Control,
    AuditFinding,
    Incident,
    Vendor,
)
HISTORY_QUARTERS = 6


def sample_document() -> dict[str, Any]:
    raw = resources.files("app").joinpath("data/sample_tenant.json").read_text(encoding="utf-8")
    doc: dict[str, Any] = json.loads(raw)
    return doc


def delete_tenant(db: Session, tenant: Tenant) -> None:
    for model in TENANT_TABLES:
        db.execute(delete(model).where(model.tenant_id == tenant.id))  # type: ignore[attr-defined]
    db.delete(tenant)
    db.flush()


def _ago(as_of: date, days: int | None) -> date | None:
    return None if days is None else as_of - timedelta(days=days)


def load_sample(db: Session, *, as_of: date | None = None, replace: bool = False) -> Tenant:
    doc = sample_document()
    as_of = as_of or datetime.now(UTC).date()
    noon = datetime.combine(as_of, time(12, 0), tzinfo=UTC)
    existing = db.scalar(select(Tenant).where(Tenant.slug == doc["tenant"]["slug"]))
    if existing is not None:
        if not replace:
            raise ValueError(f"Tenant '{existing.slug}' already exists")
        delete_tenant(db, existing)

    t = doc["tenant"]
    tenant = Tenant(slug=t["slug"], name=t["name"], industry=t["industry"], is_sample=True)
    db.add(tenant)
    db.flush()
    password_hash = hash_password(doc["sample_password"])
    for u in doc["users"]:
        db.add(User(tenant_id=tenant.id, password_hash=password_hash, **u))

    risks = [
        Risk(
            tenant_id=tenant.id,
            ref=r["ref"],
            title=r["title"],
            category=r["category"],
            owner=r["owner"],
            likelihood=r["now"][0],
            impact=r["now"][1],
            prior_likelihood=r["prior"][0],
            prior_impact=r["prior"][1],
            appetite=r["appetite"],
            status=r["status"],
            treatment=r["treatment"],
            due_date=_ago(as_of, -r["due_in_days"]),
        )
        for r in doc["risks"]
    ]
    vendors = [
        Vendor(
            tenant_id=tenant.id,
            ref=v["ref"],
            name=v["name"],
            service=v["service"],
            tier=v["tier"],
            data_access=v["data_access"],
            last_assessed=_ago(as_of, v["assessed_days_ago"]),
            open_findings=v["open_findings"],
            has_soc2_report=v["has_soc2_report"],
            concentration=v["concentration"],
        )
        for v in doc["vendors"]
    ]
    db.add_all(risks)
    db.add_all(vendors)
    for c in doc["controls"]:
        db.add(
            Control(
                tenant_id=tenant.id,
                framework=c["framework"],
                ref=c["ref"],
                title=c["title"],
                owner=c["owner"],
                status=c["status"],
                last_tested=_ago(as_of, c["tested_days_ago"]),
            )
        )
    for f in doc["findings"]:
        fields = {k: v for k, v in f.items() if k != "due_in_days"}
        db.add(AuditFinding(tenant_id=tenant.id, due_date=as_of + timedelta(days=f["due_in_days"]), **fields))
    for i in doc["incidents"]:
        detected = noon - timedelta(days=i["detected_days_ago"])
        hours = i["hours_to_resolve"]
        db.add(
            Incident(
                tenant_id=tenant.id,
                ref=i["ref"],
                title=i["title"],
                severity=i["severity"],
                category=i["category"],
                status=i["status"],
                detected_at=detected,
                resolved_at=detected + timedelta(hours=hours) if hours is not None else None,
                customer_impact=i["customer_impact"],
                summary=i["summary"],
            )
        )

    # Metric history. Series that the registers can answer for the latest quarters are derived from
    # them, so the trend line and the register never disagree.
    periods = quarters_back(quarter_of(as_of), HISTORY_QUARTERS)
    series: dict[str, list[float]] = {k: list(v) for k, v in doc["metrics"].items() if not k.startswith("_")}
    live = [r for r in risks if r.status != "closed"]
    series["risk_exposure"] += [
        float(sum(r.prior_likelihood * r.prior_impact for r in live)),
        float(sum(r.likelihood * r.impact for r in live)),
    ]
    critical = [v for v in vendors if v.tier <= 2]
    current = [v for v in critical if v.last_assessed and (as_of - v.last_assessed).days <= STALE_AFTER_DAYS]
    series["vendors_assessed_pct"].append(round(len(current) / len(critical) * 100, 1))
    for metric, values in series.items():
        if len(values) != HISTORY_QUARTERS:
            raise ValueError(f"Sample metric '{metric}' needs {HISTORY_QUARTERS} values")
        for period, value in zip(periods, values, strict=True):
            db.add(
                MetricSnapshot(
                    tenant_id=tenant.id,
                    metric=metric,
                    period=period,
                    period_end=quarter_end(period),
                    value=float(value),
                    source="sample",
                )
            )
    db.commit()
    return tenant
