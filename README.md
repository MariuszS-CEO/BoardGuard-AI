# BoardGuard AI

**Board-ready security reporting, grounded in your own evidence.** BoardGuard AI turns security, compliance,
risk, incident and operational metrics into board decks, executive summaries, audit status reports, due-diligence
packs and investor updates as PowerPoint and PDF, and gives directors a Board Assistant that answers in plain
English with a citation for every fact.

[![CI](https://github.com/MariuszS-CEO/BoardGuard-AI/actions/workflows/ci.yml/badge.svg)](https://github.com/MariuszS-CEO/BoardGuard-AI/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.12-blue) ![FastAPI](https://img.shields.io/badge/FastAPI-API-009688) ![LangChain](https://img.shields.io/badge/LangChain-optional_LLM-1c3c3c) ![React](https://img.shields.io/badge/React-18-61dafb) ![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-336791) ![Azure](https://img.shields.io/badge/Azure-Terraform-0078d4) ![License](https://img.shields.io/badge/license-MIT-green)

> Every screenshot, figure and example report comes from **Brightpath Cloud (sample)**, a fictional organization
> bundled for demos. Its people, vendors and numbers are invented. Scores, readiness levels and narratives are
> internal management metrics. They are **not an audit opinion, a certification, legal advice or investment advice**.

---

## Product Vision

Security leaders spend days each quarter turning tool exports into slides, and directors still ask the same
questions: *Are we more secure than last quarter? What are our top risks? Are we audit ready? Which vendors expose
us most? What do you need from the board?*

BoardGuard AI aims to make the board conversation about cyber risk as rigorous as the one about financial results:

- **One source of truth.** Metrics, registers and findings flow into one tenant-scoped model, and every report,
  chart and answer reads from it.
- **Narratives you can defend.** Each sentence is generated from computed facts and carries citations to the
  underlying KPI snapshot, risk, control, finding, incident or vendor.
- **AI that cannot invent numbers.** A deterministic local engine writes the narrative with no API key. An optional
  LLM, through LangChain, may only rephrase it, and any output with a new number or record reference is discarded.
- **Board-native output.** Editable PowerPoint with native charts and a print-ready PDF, generated in seconds for
  each audience: the board, executives, auditors, acquirers and investors.

## Executive Overview

| Capability | What it delivers | Sample result (Brightpath Cloud, sample, Q4 2026) |
|---|---|---|
| **Board report generation** | 13-slide board deck: headline KPIs, narrative, index trend, top risks, risk movement, audit, vendors, incidents, recommendations, decisions requested | Board Security Index **82.8** (+6.1 vs Q3 2026) |
| **Executive summaries** | Two-minute read: headline, KPI movement, where risk sits, three priorities | Open critical vulnerabilities **87 → 52** |
| **Quarterly security reviews** | KPIs against targets, dimension scores, vulnerability and detection trends, incidents | Mean time to detect **14 h**, to contain **27 h** |
| **Audit status reports** | SOC 2 and ISO 27001 readiness, open and overdue findings, control gaps, actions before fieldwork | ISO 27001 **audit ready (94%)**; SOC 2 **ready with exceptions (80%)**, 1 overdue finding |
| **Due diligence reports** | Program overview, assurance status, incident history, third parties, disclosed gaps | 8 incidents in history, 4 risks above appetite disclosed |
| **Investor reports** | Security as a growth enabler: trajectory, availability, assurance, material risks, priorities | Index **+20.1** since Q3 2025; availability **99.97%** |
| **Strategic recommendations** | Prioritized decisions with owner, horizon and evidence | 4 P1 actions, e.g. *Reassess Signalbox Support and require independent assurance* |
| **Board Assistant** | Plain-English answers to directors' questions, with sources | *"What vendors create the most exposure?"* → Signalbox Support (85/100), Ledgerline Payments (77) |

**Reference narrative** produced by the local engine for the sample tenant:

> Cybersecurity maturity improved significantly through accelerated vulnerability remediation and stronger vendor
> governance practices. The Board Security Index rose from 76.7 to 82.8 in Q4 2026, while program maturity moved
> from 3.0 to 3.3 on a five-point scale aligned to NIST CSF 2.0. Aggregate residual risk exposure fell 10% quarter
> over quarter (135 to 121) and is 34% lower than Q3 2025.

Example outputs generated from the sample tenant: [board report (PPTX)](docs/examples/board-report.pptx) ·
[board report (PDF)](docs/examples/board-report.pdf) · [investor report (PPTX)](docs/examples/investor-report.pptx) ·
[investor report (PDF)](docs/examples/investor-report.pdf).

## Screenshots

Captured from the running app (headless Chrome, 1440 px wide) with the fictional sample tenant.

**Report workspace**: AI executive narrative with citations, headline KPIs, trends and one-click generation of the seven report types.

![Report workspace](docs/screenshots/report-workspace.png)

**Board report preview**: the same structured document that renders to PowerPoint and PDF.

![Board report preview](docs/screenshots/board-report-preview.png)

**Board Assistant**: a board member asks *"What are our top risks?"* and *"Are we audit ready?"*.

![Board Assistant](docs/screenshots/board-assistant.png)

**Investor Security Update** and **Audit Status Report** previews.

![Investor report preview](docs/screenshots/investor-report-preview.png)

![Audit status report preview](docs/screenshots/audit-status-preview.png)

## Architecture Diagram

```mermaid
flowchart LR
  subgraph Sources["Tenant data"]
    KPI["Quarterly KPI snapshots"]
    REG["Risk register"]
    GRC["Controls and audit findings"]
    INC["Incidents"]
    VEN["Vendors"]
  end

  subgraph API["FastAPI service"]
    AUTH["Auth, RBAC, tenant scoping, audit log"]
    AN["Analytics: Board Security Index, risk exposure, audit readiness, vendor exposure"]
    NAR["Local narrative engine with citations"]
    LLM["Optional LangChain chain with grounding check"]
    REC["Strategic recommendations"]
    DOC["ReportDocument: 7 report types"]
    PPT["PowerPoint renderer (python-pptx)"]
    PDF["PDF renderer (ReportLab)"]
    BA["Board Assistant"]
  end

  DB[("PostgreSQL")]
  WEB["React web app"]
  MODEL["OpenAI-compatible model, optional"]

  Sources --> DB
  DB --> AN
  AN --> NAR
  AN --> REC
  NAR --> LLM
  LLM -.-> MODEL
  NAR --> DOC
  REC --> DOC
  DOC --> DB
  DOC --> PPT
  DOC --> PDF
  AN --> BA
  BA --> LLM
  WEB --> AUTH
  AUTH --> DOC
  AUTH --> BA
```

On Azure the same containers run in Azure Container Apps inside a VNet, with PostgreSQL Flexible Server on private
access, secrets in Key Vault read through a managed identity, and logs in Log Analytics. More detail, including the
AI guardrails and the security model, is in [docs/architecture.md](docs/architecture.md).

## Demo Scenarios

All scenarios use the fictional Brightpath Cloud (sample) workspace; see [Sample sign-in](#sample-sign-in).

1. **Quarterly board pack in under a minute.** Sign in as `ciso@brightpath.example`, open the Report workspace and
   click **Generate** on *Board Cybersecurity Report*. Review the preview, then download PowerPoint and PDF. The
   headline reads *"Cybersecurity maturity improved significantly through accelerated vulnerability remediation and
   stronger vendor governance practices."* and links to `patch_sla_pct@2026-Q4` and `vendors_assessed_pct@2026-Q4`.
2. **Director preparation.** Sign in as `board@brightpath.example` and ask the Board Assistant:
   - *What are our top risks?* → "Your top risk is R-003 critical vendor breach exposing customer data with a
     residual score of 16 of 25. 3 of the top 5 risks sit above the board's risk appetite."
   - *Are we audit ready?* → "Mostly, with exceptions to close first. ISO 27001: audit ready (94% control
     effectiveness); SOC 2: ready with exceptions (80% control effectiveness). This is an internal readiness view,
     not an audit opinion." (cites F-101, F-102, SOC 2 C1.1 and more)
   - *What vendors create the most exposure?* → "Signalbox Support (customer support desk) creates the most exposure
     with a score of 85 of 100, followed by Ledgerline Payments (77)."
   - *How has risk changed over time?* → "Risk is trending down. Aggregate residual exposure moved from 182 in Q3 2025
     to 121 in Q4 2026, a 34% reduction." Two risks rose this quarter: R-009 (AI model APIs) and R-007.
3. **Audit committee.** Generate the *Audit Status Report*: SOC 2 shows one high-severity finding in remediation
   (F-101), one overdue finding (F-102) and one untested control (C1.1), with actions and owners.
4. **Investor update or diligence request.** Generate the *Investor Security Update* or *Security Due Diligence
   Pack*. Both reuse the same figures and add the disclaimers each audience needs.
5. **Evidence drill-down.** As the CISO or CFO, click any citation chip to open the source record in **Evidence**.
6. **Least privilege.** A board member can read reports and ask questions but cannot open raw registers or generate
   reports; an analyst can browse evidence but not generate; only the admin can manage users.

## Business Impact

These are the outcomes the product is designed to deliver. They are product goals, not measured customer results.

- **Hours, not days, to a board pack.** Replace manual spreadsheet-to-slide work with a generated deck that the
  security leader reviews and edits.
- **Consistent numbers everywhere.** Board, investor, audit and diligence outputs read the same computed facts, so
  figures do not drift between documents.
- **Defensible narratives.** Every statement traces to a record, which supports audit committee challenge and
  reduces the risk of overstated claims.
- **Better board questions.** Directors explore top risks, readiness, vendors and trends themselves, in plain English.
- **Faster due diligence and enterprise sales.** A consistent security narrative and disclosed gaps are ready
  whenever an acquirer, investor or large customer asks.
- **Privacy by default.** The full product runs without sending data to any model provider; LLM phrasing is opt-in.

---

## Quick start

### Docker Compose (PostgreSQL, API, web)

```bash
cp .env.example .env              # local-only example values
docker compose up --build -d
docker compose run --rm api boardguard load-sample   # fictional Brightpath Cloud (sample) tenant
```

Web app: http://localhost:8080 · API docs: http://localhost:8000/api/docs

### Without Docker

Requires Python 3.12+ and Node.js 20+.

```bash
make install        # api/.venv with dev extras, web/node_modules
make demo           # SQLite database with migrations and the sample tenant
make dev-api        # API on :8000
make dev-web        # web on :5173 (proxies /api to :8000)
make examples       # regenerate docs/examples from the sample tenant
```

### Sample sign-in

Demo-only accounts in the fictional `brightpath` workspace. Password for all of them: **`BoardGuard-Demo-2026!`**

| Email | Role | Can do |
|---|---|---|
| `ciso@brightpath.example` | security_lead | Everything except user management |
| `cfo@brightpath.example` | executive | Summary, evidence, generate and download reports, assistant |
| `board@brightpath.example` | board_member | Summary, read and download reports, assistant |
| `analyst@brightpath.example` | analyst | Summary, evidence, read reports, assistant |
| `admin@brightpath.example` | admin | Everything, including users and roles |

The sample tenant is for local demos only. `boardguard load-sample` refuses to run when `BG_ENVIRONMENT=production`.

## How it works

### Reports

`POST /api/v1/reports` builds a structured `ReportDocument` for one of seven types (`board_report`,
`executive_summary`, `quarterly_security_review`, `audit_status`, `due_diligence`, `investor_report`,
`strategic_recommendations`) and stores it. `GET /api/v1/reports/{id}/download?format=pptx|pdf` renders the stored
document, so the preview, the deck and the PDF always match. From the command line:

```bash
boardguard render --tenant brightpath --type board_report --out ./out
```

Decks use a 16:9 layout with native PowerPoint charts, paginated tables, evidence references on each narrative
slide, and a closing *Basis of preparation* slide. Document properties name BoardGuard AI and the tenant.

### AI narrative engine

- **Local (default).** `app/ai/narrative.py` writes the narrative from analytics facts with deterministic rules:
  the verb follows the quarter-over-quarter Board Security Index change and the drivers are the dimensions whose
  weighted contribution moved most. No key or network access is needed.
- **Optional LLM.** Set `BG_LLM_PROVIDER=openai_compatible`, `BG_LLM_BASE_URL`, `BG_LLM_MODEL` and `BG_LLM_API_KEY`
  (any OpenAI-compatible endpoint, including Azure OpenAI), and install the `llm` extra. A LangChain chain
  (`prompt | model | parser`) rephrases each statement for the audience. Output that adds a number or record
  reference, fails, or times out is discarded, and the local text is kept. Prompts and example questions live in
  [`api/app/ai/prompts.toml`](api/app/ai/prompts.toml).

### Board Assistant

`POST /api/v1/assistant/ask` routes the question to an intent (top risks, audit readiness, vendor exposure, risk
trend, incidents, program maturity), answers from the tenant's records, and returns the answer, a supporting table
or bullets, citations and follow-up questions. The optional LLM may rephrase the answer under the same grounding check.

### Board Security Index

A weighted 0-100 composite: program maturity 25%, vulnerability remediation 20%, detection and response 15%,
identity 10%, endpoint 10%, vendor governance 10%, recovery readiness 10%. Weights are product defaults defined in
`app/services/analytics.py`.

## Azure deployment (Terraform)

`infra/terraform` provisions a resource group, Log Analytics, a VNet, PostgreSQL Flexible Server 16 (private access,
TLS required, zone-redundant HA and geo-redundant backups in prod), a user-assigned managed identity with *Key Vault
Secrets User*, a Container Apps environment with the API (internal ingress), the web app (external ingress) and a
migration job. Secrets (PostgreSQL admin password, database URL, optional LLM key) are read from an existing Key Vault.

```bash
cd infra/terraform
cp terraform.tfvars.example terraform.tfvars   # set subscription_id, images and key_vault_id
terraform init && terraform plan
```

The example values are placeholders (`00000000-...` subscription and Key Vault IDs). Configure a remote state backend
(see `versions.tf`) before real use, then run the migration job once per release.

## Testing and CI

```bash
make lint                                   # ruff, ruff format --check, mypy, tsc
make test                                   # pytest on SQLite with coverage
BG_TEST_DATABASE_URL=postgresql+psycopg://user:pass@localhost:5432/bg_test make test-pg
make tf-check                               # terraform fmt -check and validate
```

Tests cover authentication and lockout, RBAC per role, tenant isolation, admin and audit log, every report type
rendering to valid PPTX and PDF, document metadata, exact sample figures, the four board questions, the grounding
check, and the LLM path with a fake LangChain model (accepted, rejected and failing outputs).

GitHub Actions (`.github/workflows/ci.yml`) runs lint, types and tests on SQLite and PostgreSQL, applies migrations,
checks the schema has no drift, loads the sample and renders reports, verifies the sample is refused in production,
builds the web app, validates Terraform, checks the Compose file and builds both container images.

## Repository layout

```
api/                 FastAPI service
  app/ai/            narrative engine, LangChain layer, Board Assistant, prompts.toml
  app/services/      analytics, recommendations, report assembly, PPTX and PDF renderers, sample loader
  app/routers/       auth, insights and evidence, reports, assistant, admin
  app/data/          fictional sample tenant
  alembic/           database migrations
  tests/             pytest suite (SQLite and PostgreSQL)
web/                 React + TypeScript app (Vite, nginx image)
infra/terraform/     Azure Container Apps, PostgreSQL, Key Vault, Log Analytics
docs/                architecture notes, screenshots, example board and investor reports
```

## Notes

- Brightpath Cloud (sample), its users (`@brightpath.example`), vendors and incidents are fictional. Vendor names are
  invented and do not refer to real companies.
- Outputs are internal management metrics. They are not an audit opinion, certification, external rating, legal
  advice or investment advice, and investor material is not an offer of securities.
- Data connectors for specific GRC, SIEM, scanner and ticketing products, and enterprise SSO (OIDC / Microsoft Entra
  ID), are on the roadmap; today data is loaded into the documented tables.

## License

[MIT](LICENSE) © 2026 MariuszS-CEO
