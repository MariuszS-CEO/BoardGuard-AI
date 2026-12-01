"""Turns a tenant's raw metrics and registers into board-level facts.

Everything here is deterministic and pure (no I/O after ``load_tenant_data``), so the same facts feed
the dashboards, every report type, the narrative engine and the Board Assistant. Scores are internal
management metrics, not an audit opinion or an external rating.
"""

import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AuditFinding, Control, Incident, MetricSnapshot, Risk, Tenant, Vendor


@dataclass(frozen=True)
class Citation:
    """Pointer to the record a statement is based on, e.g. ``R-003`` or ``patch_sla_pct@2026-Q4``."""

    ref: str
    kind: str  # metric | risk | control | finding | incident | vendor
    label: str


@dataclass(frozen=True)
class MetricDef:
    key: str
    label: str
    unit: str  # "%", "h", "d", "", "/5"
    higher_is_better: bool
    target: float | None = None
    decimals: int = 0

    def fmt(self, value: float) -> str:
        number = f"{value:,.{self.decimals}f}"
        return {"%": f"{number}%", "h": f"{number} h", "d": f"{number} d", "/5": f"{number} / 5"}.get(
            self.unit, number
        )


METRICS: dict[str, MetricDef] = {
    m.key: m
    for m in (
        MetricDef("maturity_score", "Program maturity (NIST CSF 2.0 aligned)", "/5", True, 3.5, 1),
        MetricDef("patch_sla_pct", "Critical vulnerabilities fixed within SLA", "%", True, 95),
        MetricDef("critical_vulns_open", "Open critical vulnerabilities", "", False, 25),
        MetricDef("vuln_mttr_days", "Mean time to remediate critical vulnerabilities", "d", False, 15),
        MetricDef("mfa_coverage_pct", "Workforce MFA coverage", "%", True, 100),
        MetricDef("edr_coverage_pct", "Endpoint detection and response coverage", "%", True, 98),
        MetricDef("mttd_hours", "Mean time to detect", "h", False, 12),
        MetricDef("mttr_hours", "Mean time to contain", "h", False, 24),
        MetricDef("phishing_click_pct", "Phishing simulation click rate", "%", False, 4, 1),
        MetricDef("vendors_assessed_pct", "Critical vendors with a current assessment", "%", True, 95),
        MetricDef("backup_restore_success_pct", "Backup restore test success", "%", True, 98),
        MetricDef("availability_pct", "Customer platform availability", "%", True, 99.95, 2),
        MetricDef("risk_exposure", "Aggregate residual risk exposure", "", False, None),
    )
}


def _clamp(value: float) -> float:
    return max(0.0, min(100.0, value))


@dataclass(frozen=True)
class Dimension:
    key: str
    label: str
    weight: float
    metrics: tuple[str, ...]
    score: Callable[[dict[str, float]], float]


# Board Security Index: a weighted 0-100 composite. Weights are a documented product default.
DIMENSIONS: tuple[Dimension, ...] = (
    Dimension(
        "maturity", "Program maturity", 0.25, ("maturity_score",), lambda m: m["maturity_score"] / 5 * 100
    ),
    Dimension(
        "vulnerability", "Vulnerability remediation", 0.20, ("patch_sla_pct",), lambda m: m["patch_sla_pct"]
    ),
    Dimension(
        "identity", "Identity protection", 0.10, ("mfa_coverage_pct",), lambda m: m["mfa_coverage_pct"]
    ),
    Dimension(
        "endpoint", "Endpoint protection", 0.10, ("edr_coverage_pct",), lambda m: m["edr_coverage_pct"]
    ),
    Dimension(
        "detection",
        "Detection and response",
        0.15,
        ("mttd_hours", "mttr_hours"),
        lambda m: (_clamp(100 - 2 * m["mttd_hours"]) + _clamp(100 - m["mttr_hours"])) / 2,
    ),
    Dimension(
        "third_party",
        "Vendor governance",
        0.10,
        ("vendors_assessed_pct",),
        lambda m: m["vendors_assessed_pct"],
    ),
    Dimension(
        "resilience",
        "Recovery readiness",
        0.10,
        ("backup_restore_success_pct",),
        lambda m: m["backup_restore_success_pct"],
    ),
)


@dataclass
class TenantData:
    tenant: Tenant
    as_of: date
    periods: list[str]  # oldest first
    series: dict[str, dict[str, float]]  # metric -> period -> value
    risks: list[Risk]
    controls: list[Control]
    findings: list[AuditFinding]
    incidents: list[Incident]
    vendors: list[Vendor]

    @property
    def current(self) -> str:
        return self.periods[-1]

    @property
    def prior(self) -> str:
        return self.periods[-2] if len(self.periods) > 1 else self.periods[-1]

    def value(self, metric: str, period: str | None = None) -> float:
        return self.series[metric][period or self.current]

    def metrics_at(self, period: str) -> dict[str, float]:
        return {k: v[period] for k, v in self.series.items() if period in v}


def quarter_of(day: date) -> str:
    return f"{day.year}-Q{(day.month - 1) // 3 + 1}"


def quarter_end(period: str) -> date:
    year, q = int(period[:4]), int(period[-1])
    first_of_next = date(year + (q == 4), 1 if q == 4 else q * 3 + 1, 1)
    return first_of_next - timedelta(days=1)


def quarters_back(period: str, n: int) -> list[str]:
    """The ``n`` quarters ending with ``period``, oldest first."""
    year, q = int(period[:4]), int(period[-1])
    out = []
    for _ in range(n):
        out.append(f"{year}-Q{q}")
        q -= 1
        if q == 0:
            q, year = 4, year - 1
    return out[::-1]


def quarter_label(period: str) -> str:
    return f"Q{period[-1]} {period[:4]}"


def load_tenant_data(db: Session, tenant: Tenant | uuid.UUID, as_of: date | None = None) -> TenantData:
    if not isinstance(tenant, Tenant):
        loaded = db.get(Tenant, tenant)
        if loaded is None:
            raise LookupError("Unknown tenant")
        tenant = loaded
    tid = tenant.id
    snapshots = db.scalars(select(MetricSnapshot).where(MetricSnapshot.tenant_id == tid)).all()
    series: dict[str, dict[str, float]] = {}
    for s in snapshots:
        series.setdefault(s.metric, {})[s.period] = s.value
    periods = sorted({s.period for s in snapshots})
    if not periods:
        raise LookupError("Tenant has no metric history yet")
    return TenantData(
        tenant=tenant,
        as_of=as_of or datetime.now(UTC).date(),
        periods=periods,
        series=series,
        risks=list(db.scalars(select(Risk).where(Risk.tenant_id == tid).order_by(Risk.ref))),
        controls=list(
            db.scalars(
                select(Control).where(Control.tenant_id == tid).order_by(Control.framework, Control.ref)
            )
        ),
        findings=list(
            db.scalars(select(AuditFinding).where(AuditFinding.tenant_id == tid).order_by(AuditFinding.ref))
        ),
        incidents=list(
            db.scalars(
                select(Incident).where(Incident.tenant_id == tid).order_by(Incident.detected_at.desc())
            )
        ),
        vendors=list(db.scalars(select(Vendor).where(Vendor.tenant_id == tid).order_by(Vendor.ref))),
    )


def metric_citation(metric: str, period: str) -> Citation:
    return Citation(f"{metric}@{period}", "metric", f"{METRICS[metric].label}, {quarter_label(period)}")


# --------------------------------------------------------------------------- Board Security Index


@dataclass(frozen=True)
class IndexResult:
    period: str
    score: float
    dimensions: dict[str, float]  # dimension key -> 0-100

    def contribution(self, key: str) -> float:
        dim = next(d for d in DIMENSIONS if d.key == key)
        return self.dimensions[key] * dim.weight


def security_index(data: TenantData, period: str | None = None) -> IndexResult:
    period = period or data.current
    metrics = data.metrics_at(period)
    dims = {d.key: round(_clamp(d.score(metrics)), 1) for d in DIMENSIONS}
    score = sum(dims[d.key] * d.weight for d in DIMENSIONS)
    return IndexResult(period=period, score=round(score, 1), dimensions=dims)


def index_trend(data: TenantData) -> list[IndexResult]:
    return [security_index(data, p) for p in data.periods]


@dataclass(frozen=True)
class KpiRow:
    metric: str
    label: str
    current: float
    prior: float
    target: float | None
    improved: bool | None  # None when unchanged

    @property
    def display(self) -> str:
        return METRICS[self.metric].fmt(self.current)

    @property
    def prior_display(self) -> str:
        return METRICS[self.metric].fmt(self.prior)

    @property
    def target_display(self) -> str:
        return METRICS[self.metric].fmt(self.target) if self.target is not None else "n/a"

    @property
    def on_target(self) -> bool | None:
        if self.target is None:
            return None
        better = METRICS[self.metric].higher_is_better
        return self.current >= self.target if better else self.current <= self.target


def kpi_rows(data: TenantData) -> list[KpiRow]:
    rows = []
    for key, m in METRICS.items():
        if key not in data.series or data.current not in data.series[key]:
            continue
        cur, pri = data.value(key), data.series[key].get(data.prior, data.value(key))
        improved = None if cur == pri else (cur > pri) == m.higher_is_better
        rows.append(KpiRow(key, m.label, cur, pri, m.target, improved))
    return rows


# --------------------------------------------------------------------------- Risk


@dataclass(frozen=True)
class RiskView:
    risk: Risk
    score: int
    prior_score: int

    @property
    def delta(self) -> int:
        return self.score - self.prior_score

    @property
    def above_appetite(self) -> bool:
        return self.score > self.risk.appetite

    @property
    def trend(self) -> str:
        return "up" if self.delta > 0 else "down" if self.delta < 0 else "flat"

    @property
    def citation(self) -> Citation:
        return Citation(self.risk.ref, "risk", self.risk.title)


def risk_views(data: TenantData) -> list[RiskView]:
    views = [
        RiskView(r, r.likelihood * r.impact, r.prior_likelihood * r.prior_impact)
        for r in data.risks
        if r.status != "closed"
    ]
    return sorted(views, key=lambda v: (-v.score, -v.delta, v.risk.ref))


def top_risks(data: TenantData, n: int = 5) -> list[RiskView]:
    return risk_views(data)[:n]


def risk_exposure(views: list[RiskView]) -> tuple[int, int]:
    """(current, prior) aggregate residual exposure: sum of likelihood x impact."""
    return sum(v.score for v in views), sum(v.prior_score for v in views)


@dataclass(frozen=True)
class RiskTrend:
    series: list[tuple[str, float]]
    current: float
    prior: float
    first: float
    increased: list[RiskView]
    decreased: list[RiskView]
    above_appetite: list[RiskView]

    @property
    def qoq_pct(self) -> float:
        return round((self.current - self.prior) / self.prior * 100, 1) if self.prior else 0.0

    @property
    def total_pct(self) -> float:
        return round((self.current - self.first) / self.first * 100, 1) if self.first else 0.0


def risk_trend(data: TenantData) -> RiskTrend:
    views = risk_views(data)
    series = [(p, data.series.get("risk_exposure", {}).get(p, 0.0)) for p in data.periods]
    return RiskTrend(
        series=series,
        current=series[-1][1],
        prior=series[-2][1] if len(series) > 1 else series[-1][1],
        first=series[0][1],
        increased=sorted((v for v in views if v.delta > 0), key=lambda v: -v.delta),
        decreased=sorted((v for v in views if v.delta < 0), key=lambda v: v.delta),
        above_appetite=[v for v in views if v.above_appetite],
    )


# --------------------------------------------------------------------------- Audit readiness


SEVERITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3}


@dataclass(frozen=True)
class FrameworkReadiness:
    framework: str
    score: float  # (effective + 0.5 * partially effective) / total
    effective: int
    partial: int
    ineffective: int
    not_tested: int
    total: int
    open_findings: list[AuditFinding]
    overdue_findings: list[AuditFinding]
    gaps: list[Control]  # anything not fully effective

    @property
    def status(self) -> str:
        blocking = any(
            f.severity in ("high", "critical") and f.status != "closed" for f in self.open_findings
        )
        critical = any(f.severity == "critical" for f in self.open_findings)
        if self.score >= 90 and not blocking and not self.overdue_findings:
            return "Audit ready"
        if self.score >= 80 and not critical:
            return "Ready with exceptions"
        return "Not ready"


@dataclass(frozen=True)
class AuditReadiness:
    frameworks: list[FrameworkReadiness]

    @property
    def overall(self) -> str:
        order = ["Not ready", "Ready with exceptions", "Audit ready"]
        return min((f.status for f in self.frameworks), key=order.index) if self.frameworks else "No data"

    @property
    def score(self) -> float:
        total = sum(f.total for f in self.frameworks)
        return round(sum(f.score * f.total for f in self.frameworks) / total, 1) if total else 0.0

    @property
    def open_findings(self) -> list[AuditFinding]:
        found = [f for fw in self.frameworks for f in fw.open_findings]
        return sorted(found, key=lambda f: (SEVERITY_ORDER[f.severity], f.due_date))

    @property
    def overdue_findings(self) -> list[AuditFinding]:
        return [f for fw in self.frameworks for f in fw.overdue_findings]


def audit_readiness(data: TenantData) -> AuditReadiness:
    out = []
    for fw in sorted({c.framework for c in data.controls}):
        controls = [c for c in data.controls if c.framework == fw]
        count = {
            s: sum(c.status == s for c in controls)
            for s in ("effective", "partially_effective", "ineffective", "not_tested")
        }
        score = (count["effective"] + 0.5 * count["partially_effective"]) / len(controls) * 100
        open_f = sorted(
            (f for f in data.findings if f.framework == fw and f.status != "closed"),
            key=lambda f: (SEVERITY_ORDER[f.severity], f.due_date),
        )
        out.append(
            FrameworkReadiness(
                framework=fw,
                score=round(score, 1),
                effective=count["effective"],
                partial=count["partially_effective"],
                ineffective=count["ineffective"],
                not_tested=count["not_tested"],
                total=len(controls),
                open_findings=open_f,
                overdue_findings=[f for f in open_f if f.due_date < data.as_of],
                gaps=[c for c in controls if c.status != "effective"],
            )
        )
    return AuditReadiness(out)


# --------------------------------------------------------------------------- Vendors

TIER_WEIGHT = {1: 35, 2: 20, 3: 5}
DATA_WEIGHT = {"none": 0, "internal": 5, "confidential": 12, "restricted": 20}
STALE_AFTER_DAYS = 365


@dataclass(frozen=True)
class VendorExposure:
    vendor: Vendor
    score: int  # 0-100
    drivers: list[str]

    @property
    def citation(self) -> Citation:
        return Citation(self.vendor.ref, "vendor", self.vendor.name)


def vendor_is_current(vendor: Vendor, as_of: date) -> bool:
    return vendor.last_assessed is not None and (as_of - vendor.last_assessed).days <= STALE_AFTER_DAYS


def vendor_exposure(data: TenantData) -> list[VendorExposure]:
    out = []
    for v in data.vendors:
        drivers = [f"tier {v.tier}", f"{v.data_access} data access"]
        score = TIER_WEIGHT[v.tier] + DATA_WEIGHT[v.data_access]
        if v.open_findings:
            score += min(6 * v.open_findings, 18)
            drivers.append(f"{v.open_findings} open finding{'s' if v.open_findings > 1 else ''}")
        if not vendor_is_current(v, data.as_of):
            score += 12
            drivers.append("assessment older than 12 months" if v.last_assessed else "never assessed")
        if not v.has_soc2_report:
            score += 8
            drivers.append("no independent assurance report")
        if v.concentration:
            score += 10
            drivers.append("single point of failure")
        out.append(VendorExposure(v, min(score, 100), drivers))
    return sorted(out, key=lambda e: (-e.score, e.vendor.ref))


# --------------------------------------------------------------------------- Incidents


@dataclass(frozen=True)
class IncidentSummary:
    period: str
    incidents: list[Incident]
    by_severity: dict[str, int]
    customer_impacting: list[Incident]
    open: list[Incident]
    mean_hours_to_resolve: float | None = None
    previous_count: int = 0
    categories: dict[str, int] = field(default_factory=dict)


def _in_quarter(when: datetime, period: str) -> bool:
    return quarter_of(when.date()) == period


def incident_summary(data: TenantData, period: str | None = None) -> IncidentSummary:
    period = period or data.current
    items = [i for i in data.incidents if _in_quarter(i.detected_at, period)]
    prev = (
        [i for i in data.incidents if _in_quarter(i.detected_at, data.prior)]
        if period == data.current
        else []
    )
    hours = [
        (i.resolved_at - i.detected_at).total_seconds() / 3600 for i in items if i.resolved_at is not None
    ]
    cats: dict[str, int] = {}
    for i in items:
        cats[i.category] = cats.get(i.category, 0) + 1
    return IncidentSummary(
        period=period,
        incidents=items,
        by_severity={s: sum(i.severity == s for i in items) for s in ("sev1", "sev2", "sev3", "sev4")},
        customer_impacting=[i for i in items if i.customer_impact],
        open=[i for i in items if i.status != "resolved"],
        mean_hours_to_resolve=round(sum(hours) / len(hours), 1) if hours else None,
        previous_count=len(prev),
        categories=cats,
    )
