# BoardGuard AI architecture

This note expands on the diagram in the README: how data becomes a board deck, where the AI sits, and
how tenants, roles and secrets are protected.

## Components

| Component | Technology | Responsibility |
|---|---|---|
| Web app | React 18, TypeScript, Vite, nginx | Report workspace, report preview and download, Board Assistant, evidence browser, settings |
| API | Python 3.12, FastAPI, SQLAlchemy 2, Alembic | Auth and RBAC, analytics, report assembly, rendering, assistant, audit log, OpenAPI at `/api/docs` |
| Narrative engine | `app/ai/narrative.py` | Deterministic natural-language generation from computed facts, with a citation on every statement |
| LLM layer (optional) | LangChain (`langchain-core`, `langchain-openai`) | Rephrases grounded statements for an audience; output is checked before use |
| Renderers | python-pptx, ReportLab | PowerPoint deck with native, editable charts, and a print-ready PDF from the same document |
| Database | PostgreSQL 16 (SQLite for local development and tests) | Multi-tenant source data, generated reports, audit log |
| Cloud | Azure Container Apps, PostgreSQL Flexible Server, Key Vault, Log Analytics (Terraform) | Private networking, managed identity, no secrets in code or state files beyond Key Vault reads |

## Data flow

1. **Ingest.** Each tenant's quarterly KPI snapshots, risk register, controls, audit findings, incidents and
   vendors are stored in tenant-scoped tables (`metric_snapshots`, `risks`, `controls`, `audit_findings`,
   `incidents`, `vendors`). The sample loader shows the expected shape; connectors for GRC, SIEM, scanners
   and ticketing systems write the same tables.
2. **Analyze.** `app/services/analytics.py` computes the Board Security Index (weighted 0-100 composite of
   seven dimensions), residual risk exposure and movement, audit readiness per framework, vendor exposure
   (0-100) and incident summaries. These functions are pure, so every surface shows identical numbers.
3. **Narrate.** `app/ai/narrative.py` turns facts into statements such as *"Cybersecurity maturity improved
   significantly through accelerated vulnerability remediation and stronger vendor governance practices."*
   The verb depends on the quarter-over-quarter index change; the drivers are the dimensions whose weighted
   contribution moved most. Each statement carries citations like `patch_sla_pct@2026-Q4` or `R-003`.
4. **Recommend.** `app/services/recommendations.py` applies transparent rules (risk above appetite,
   blocking or overdue findings, untested controls, stale critical vendors, concentration, rising risks,
   KPI gaps to target) and returns prioritized actions with owners, horizons and evidence.
5. **Assemble.** `app/services/reports.py` builds a `ReportDocument` (Pydantic) for one of seven report types.
   The document is stored as JSON in `reports`, so history, preview and downloads never drift.
6. **Render.** `render_pptx.py` and `render_pdf.py` render the stored document on download.

## AI workflow and guardrails

```
facts (analytics) -> local statements + citations -> [optional] LangChain: prompt | chat model | parser
                                                    -> grounding check -> accepted text, or local fallback
```

* Default `BG_LLM_PROVIDER=local`: no network calls, no API key, fully reproducible output.
* With `BG_LLM_PROVIDER=openai_compatible`, prompts from `app/ai/prompts.toml` ask the model to rephrase one
  statement at a time for the report's audience (board, executive, investor, auditor, diligence).
* `app/ai/engine.py::is_grounded` rejects any output that introduces a number or record reference that is not in
  the source statement, or that is empty or much longer. Rejected or failed calls keep the local text, and the
  report records which engine produced it (`narrative_engine`).
* Citations are attached by the local engine and are never taken from model output.
* The Board Assistant classifies the question into an intent (top risks, audit readiness, vendor exposure,
  risk trend, incidents, posture), answers from analytics, and may ask the model to rephrase under the same
  check. The audit log stores the intent, not the question text.

## Multi-tenancy, RBAC and security

* Every business table has `tenant_id`; every query filters by the caller's tenant, and cross-tenant ids return
  404 rather than 403.
* Roles: `admin`, `security_lead`, `analyst`, `executive`, `board_member`. Board members see summaries, reports and
  the assistant, but not raw registers. Only admins manage users; admins and security leads read the audit log.
* Passwords use bcrypt; sessions are opaque bearer tokens stored only as SHA-256 digests, revocable on logout,
  with login lockout after repeated failures and timing-equalized responses for unknown accounts.
* Security headers on the API and nginx (CSP, frame denial, no-sniff, no-referrer).
* `boardguard load-sample` refuses to run when `BG_ENVIRONMENT=production`.
* On Azure the API is internal-only behind the web app, PostgreSQL has no public endpoint and enforces TLS, and
  the managed identity reads the database URL and optional LLM key from Key Vault.

## Extending

* **New report type:** add a builder in `app/services/reports.py`, register it in `SPECS`, and allow the key in
  the `reports.report_type` check constraint (new Alembic revision).
* **New KPI:** add a `MetricDef` in `analytics.py`; include it in a `Dimension` to affect the index.
* **Enterprise SSO:** OIDC / Microsoft Entra ID can replace password login in `routers/auth.py`.
