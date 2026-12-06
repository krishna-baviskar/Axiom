# AXIOM — Zero-Loss Industrial Tender Intelligence

![AXIOM blueprint showing the path from tender documents through requirement processing to evidence-backed outputs](docs/assets/branding/axiom-banner.svg)

*An evidence-driven, self-reconciling, physics-aware industrial tender requirement compiler.*

## Run AXIOM first

**Windows PowerShell, from the repository root.** If the project is already set up, run the last command. If the services are already running, open the dashboard directly.

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
python -m venv apps/api/.venv
& apps/api/.venv/Scripts/python.exe -m pip install -e "apps/api[dev,intelligence]"
npm.cmd --prefix apps/web ci
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/dev.ps1
```

Open the [dashboard](http://127.0.0.1:3000/dashboard). Check the [API readiness response](http://127.0.0.1:8000/ready) or [interactive API docs](http://127.0.0.1:8000/docs). The launcher applies Alembic migrations and starts both services on loopback. Use the default `rules_only` setup to evaluate AXIOM without an AI provider key.

For Docker, two-terminal startup, setup checks and a first synthetic run, see [Quickstart](QUICKSTART.md).


## Overview

AXIOM helps Sales Engineers turn multi-document pump procurement tenders into evidence-linked technical requirements, commercial obligations, amendment histories, and findings. Tender evaluation spans drawings, BOQs, scans and contract clauses, where overlooked quantities, conflicting scopes or superseded conditions can change a quotation. AXIOM tracks how it accounted for source material, tests supported engineering constraints, and exposes remaining questions. **Zero-Loss is the design objective.** Fragment accounting measures the ledger’s disposition coverage and cannot establish complete semantic recall.

[Workflow](#workflow) · [Capabilities and limits](#capabilities-and-limits) · [Architecture](#architecture) · [Outputs](#outputs) · [Privacy and AI](#privacy-and-ai) · [Verification](#verification) · [Documentation](#documentation) · [Maintainer](#maintainer)

## Workflow

1. Upload digital or scanned PDFs, XLSX, PNG/JPEG, TXT, or an eligible ZIP. Select an execution profile and review processing authorization.
2. Start analysis. Review the supply scope, pump quantities, and technical or commercial records surfaced in the workspace.
3. Follow evidence back to the source. Inspect amendments, unresolved information, and the engineering inputs behind findings.
4. Ask Copilot a focused question, or export PDF, Excel, and JSON for review.

## Capabilities and limits

| Area | Implemented and exercised | Review boundaries |
| --- | --- | --- |
| Document intelligence | Validated uploads and archives, native PDF and XLSX parsing, adaptive local OCR, source fragments and coordinates | OCR symbols, difficult layouts, and spreadsheet formula intent can remain unresolved |
| Pump intelligence | Lifecycle separation, tag grouping, quantities, typed technical extraction and source references | Full field-level recall and every alternate operating point require review |
| Commercial and authority | Commercial wording, deadline views, eligibility evaluation, checklists, revision history and targeted amendment matching | Coverage varies by source. Copilot omitted a financial qualification clause in the private evaluation |
| Zero-Loss and engineering | Disposition ledger, span residuals, source/claim accounting, reverse reconstruction, priority review, deterministic checks and Z3 cores | Coverage is a diagnostic. Feasibility depends on validated inputs, applicable rules and manufacturer curves |
| Workspace and delivery | Dashboard, Pump Explorer, Evidence Explorer, compliance, engineering, revisions, Copilot, PDF/Excel/JSON | A single persisted output snapshot shared across every surface remains planned |

## Architecture

```mermaid
flowchart LR
    U["Sales Engineer"] --> W["Next.js workspace"]
    W --> API["FastAPI modular monolith"]
    API --> H["HyperCore execution"]
    H --> A["AXIOM Core extraction and reconciliation"]
    A --> P["Engineering and compliance checks"]
    A --> G["Universal AI Gateway"]
    API <--> D["SQLAlchemy and SQLite"]
    P --> D
    API --> O["Dashboard, Copilot and exports"]
```

**AXIOM Core** combines deterministic extraction, evidence grounding, and residual review. **HyperCore** coordinates profile-aware jobs, bounded processing, content-addressed caches and incremental updates. **AXIOM Copilot** uses authorized, typed tools and the **Universal AI Gateway** to answer questions with citations. [Architecture](docs/ARCHITECTURE.md) · [Processing diagrams](docs/SYSTEM_DESIGN.md) · [Algorithm references](docs/ALGORITHMS.md)

## Product walkthrough

![Pump details for a synthetic tender, including lifecycle, hydraulic parameters and evidence controls](docs/assets/screenshots/pump-detail.png)

[More synthetic screenshots](docs/assets/screenshots/README.md).

## Outputs

| Format | Intended use |
| --- | --- |
| PDF | Review pump-group specifications, key dates, commercial wording, revisions, findings, source evidence and unresolved information |
| Executive PDF | Concise supply and dated milestone overview through the PDF API’s `executive_summary=true` option |
| Excel | Filter and review tabular requirements, evidence, checklist items, amendments and the conservation ledger |
| JSON | Integrate structured `axiom-export-v2` records and database-ready tables |

See [Output compiler and format boundaries](docs/OUTPUT_COMPILER.md) and the [private-run verification summary](docs/OUTPUT_QUALITY_REPORT.md). Confidential output artifacts remain local.

## Privacy and AI

The native quickstart binds to loopback and uses local rules. For authorized optional inference, use **Settings → AI Providers** and test the selected provider. Provider credentials are handled on the backend. Hosted use requires reviewing authentication, explicit origins, secrets and TLS. [AI Gateway setup](docs/AI_GATEWAY.md) · [Privacy](docs/PRIVACY.md) · [Security](SECURITY.md)

## Verification

The last full backend result recorded for the output repair was **116 passed, 1 skipped**. Frontend Vitest recorded **28 passed**. A synthetic Playwright run verified the browser workflow and hosted authentication. The external live AI test is opt-in. [Test commands and results](docs/TESTING.md) · [Synthetic benchmark methodology](docs/BENCHMARKS.md) · [Implementation status](docs/IMPLEMENTATION_STATUS.md)

## Documentation

- [Documentation index](docs/README.md)
- [Evaluator guide](docs/EVALUATOR_GUIDE.md), [five-minute demonstration](docs/DEMONSTRATION_SCRIPT.md), and [challenge mapping](docs/CHALLENGE_REQUIREMENTS_MAPPING.md)
- **Submission safety:** see the [local export findings](docs/DOCUMENTATION_AUDIT.md#submission-blocker) before sharing the original working checkout.
- [Submission notes](NOTES.md), [interview guide](docs/INTERVIEW_GUIDE.md), and [documentation audit](docs/DOCUMENTATION_AUDIT.md)
- [Known limitations](docs/KNOWN_LIMITATIONS.md), [contributing](CONTRIBUTING.md), and [changelog](CHANGELOG.md)

## Maintainer

**Krishna Somnath Baviskar** · Computer Engineering student with an academic background in Mechanical Engineering. AXIOM was individually developed with AI-assisted development where applicable. It brings together software, AI and industrial engineering for practical tender interpretation.

[Email](mailto:krishnabaviskar40@gmail.com) · [GitHub](https://github.com/krishna-baviskar) · [LinkedIn](https://www.linkedin.com/in/krishna-baviskar/)

AXIOM builds on FastAPI, Next.js, SQLite, SQLAlchemy, PyMuPDF, RapidOCR, ONNX Runtime, Pint, Z3 and other documented dependencies. [Third-party attribution](docs/THIRD_PARTY_DEPENDENCIES.md)
