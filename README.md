# AXIOM — Zero-Loss Industrial Tender Intelligence

AXIOM transforms complex multi-document pump tender specifications, BOQs, datasheets, scanned pages, engineering diagrams, and addenda into audited, evidence-backed requirements, physics-verified feasibility findings, executable commercial compliance verdicts, and structured Excel/JSON/PDF deliverables.

## Core Capabilities

- **AXIOM Core (Zero-Loss Self-Reconciliation)**: Conservation-of-requirements ledger, span-level coverage masks with protected qualifier guards (exceptions, negations, deadlines, consequences), residual obligation recovery, structured reverse reconstruction diffs, double-entry requirement/source verification, and priority-budgeted information-debt review scheduling.
- **Deterministic Engineering Proof Engine**: Controlled **Pint** + **Decimal** engineering-unit normalization, hydraulic/shaft power ($P_{hyd} = \rho g Q H / 1000$), NPSH/efficiency/motor checks, operating-case isolation, **Z3** `SUBSET_MINIMAL_CONFLICT` core isolation, and isolated counterfactual simulations. Missing data is explicitly marked `not_stated` / `indeterminate_missing_data` — never guessed.
- **Executable Compliance & Authority Precedence**: Content-based precedence graphs (`corrigendum` > `datasheet` > `boq` > `main_spec`), surgical scope-matched amendments with revision history, **Kleene 3-valued ASTs** (`SATISFIED` / `UNSATISFIED` / `UNKNOWN`) preserving `OR` alternatives, lifecycle classification (`new_equipment`, `existing_equipment`, `dismantle`, `spare_parts`, `services`, `unrelated`, `superseded`), and evidence-cited pre-bid clarification generation.
- **HyperCore Adaptive Execution**: Directed task DAG scheduler, `Fast` / `Balanced` / `Forensic` execution profiles, disk fragment/proof caching, SQLite FTS5 search indexing, adaptive OCR escalation, and **9-step incremental addendum compilation** reusing untouched documents.
- **Universal AI Gateway (`docs/AI_GATEWAY.md`) & AXIOM Copilot (`docs/COPILOT_ARCHITECTURE.md`)**: Shared 6-provider Gateway (`local_only` / `rules_only` default) plus a persistent right-side **AXIOM Copilot** agentic sidebar across all workspace pages using 68+ allowlisted domain/proof/navigation tools, FTS5 retrieval, source citations, SSE streaming, and revision-aware answer verification.

---

## Supported Inputs & Guardrails

| Format | Parser Stack | Security & Resource Guardrails |
|---|---|---|
| **PDF** (`.pdf`) | PyMuPDF (`pymupdf`) + selective `pdfplumber` tables + OpenCV/PaddleOCR | Page limit (`AXIOM_MAX_PDF_PAGES=500`), magic-byte verification, adaptive raster DPI cap |
| **Spreadsheets** (`.xlsx`, `.xlsm` rejected if macro-bearing) | `openpyxl` (`data_only=False`/`True`, `read_only=False` for merged-range resolution) | Blocks `xl/vbaProject.bin`, `activeX`, `macrosheets`; cell budget (`250,000`/sheet); formula neutralization on export |
| **Images / Scans** (`.png`, `.jpg`, `.jpeg`) | OpenCV preprocessing + lazy `PaddleOCR` | Pixel ceiling (`80,000,000` px), rotation/blur quality scoring |
| **Text / Archives** (`.txt`, `.csv`, `.zip`) | Normalized fragment canonicalizer / safe ZIP unpacker | Upload size ceiling (`100 MB`), `resolve_confined_path`, ZIP traversal/symlink/ratio-bomb protection |

---

## Quick Start

### Option A — Native Windows Local Development (Loopback Default)

#### Prerequisites
- Python 3.12+ (tested on Python 3.14.2) with `apps/api/.venv`
- Node.js 22+ & npm 10+

#### Setup & Run

```powershell
# 1. Configure environment (keep secrets out of Git)
Copy-Item .env.example .env

# 2. Backend virtual environment & dependencies (includes Pint, Z3, PyMuPDF, OpenCV, PaddleOCR)
python -m venv apps/api/.venv --system-site-packages
apps\api\.venv\Scripts\python.exe -m pip install -e "apps/api[dev,intelligence]"

# 3. Database migration (SQLite WAL + FTS5 under ./var/data/axiom.db)
apps\api\.venv\Scripts\python.exe scripts/axiom.py migrate

# 4. Frontend dependencies & OpenAPI contract sync
npm --prefix apps/web install
apps\api\.venv\Scripts\python.exe scripts/axiom.py sync-contracts

# 5. Launch API (127.0.0.1:8000) and Next.js workspace UI (127.0.0.1:3000)
powershell -ExecutionPolicy Bypass -File scripts/dev.ps1
```

Open `http://127.0.0.1:3000` for the landing page, or `http://127.0.0.1:3000/dashboard` for the workbench.

### Option B — Reproducible Docker Compose (Local Loopback)

```bash
cp .env.example .env
docker compose up --build
```

Optional local Ollama sidecar (`--profile ollama`):

```bash
AXIOM_AI_PROVIDER=ollama AXIOM_OLLAMA_ENDPOINT=http://ollama:11434 \
  docker compose --profile ollama up --build
```

### Option C — Authenticated Hosted / Production Docker Override

Public or team-exposed deployments MUST require authentication, HTTPS cookies, and explicit origins via [`compose.hosted.yaml`](compose.hosted.yaml):

```bash
export AXIOM_AUTH_TOKEN_SECRET="$(openssl rand -hex 32)"
export AXIOM_CREDENTIAL_ENCRYPTION_KEY="$(openssl rand -hex 32)"
export AXIOM_ALLOWED_ORIGINS='["https://axiom.example.com"]'
export NEXT_PUBLIC_API_BASE_URL="https://axiom.example.com"
docker compose -f compose.yaml -f compose.hosted.yaml up --build -d
```

> Startup intentionally **fails closed** in `hosted` / `production` modes if `AXIOM_AUTH_MODE=disabled`, `AXIOM_AUTH_TOKEN_SECRET < 16 chars`, or `AXIOM_ALLOWED_ORIGINS` contains `*`.

---

## Usage Walkthrough

1. **Create Tender Pack (`/tenders/new`)**: Upload base PDFs, Excel BOQs, datasheets, raster scans, and addenda. Select `Fast`, `Balanced`, or `Forensic` profile and confirm local vs authorized external AI data policy.
2. **Inspect Live Processing & Pumps (`/tenders/[id]/processing`, `/pumps`)**: Follow SSE stage progress, review consolidated pump tags separated from existing/dismantled assets, and trace normalized units (`m^3/h`, `m`, `kW`, `bar`).
3. **Audit Zero-Loss & Engineering (`/zero-loss`, `/engineering`)**: Inspect span coverage masks, residual recoveries, Z3 `unsat_core` conflict sets, and run hypothetical counterfactual duty scenarios safely without corrupting source facts.
4. **Apply Subsequent Addenda (`/revisions`, `/clarifications`)**: Upload new corrigenda mid-workflow, trigger HyperCore incremental recompilation (`POST /api/v1/tenders/{id}/hypercore/incremental-run`), confirm only targeted requirements revise cleanly, and resolve generated pre-bid clarifications.
5. **Export (`json`, `xlsx`, `pdf`) (`/export`)**: Download schema-validated `axiom-export-v2` JSON (paired with 13 database-ready warehouse tables), formula-safe multi-sheet Excel summary workbook, or printable PDF engineering report.

---

## Runtime AI Providers & Privacy Modes

- **`local_only` / `rules_only` (Default)**: Confidential tender analysis executes locally by default; zero external data leaves the host, and `:cloud` proxy tags in Ollama are automatically rejected under strict local mode.
- **Six Gateway Providers (`docs/AI_GATEWAY.md`)**: Supports **Local Ollama** (`http://localhost:11434`), **Ollama Cloud API** (`https://ollama.com`), **OpenRouter** (`https://openrouter.ai/api/v1` with dynamic `/models` discovery & pricing), **OpenCode Zen** (`https://opencode.ai/zen/v1` with multi-protocol dispatch across `/responses`, `/messages`, `:generateContent`, and `/chat/completions`), **Google Gemini**, and configurable **OpenAI-compatible** URLs (`CUSTOM_AI_BASE_URL`).
- **Cloud Authorization & Budget Controls**: External cloud calls require explicit `AXIOM_ALLOW_CLOUD_PROCESSING=true`, acknowledged workspace consent per provider, and `external_data_authorized=true` per run. Configure providers, routing profiles (`Local Private`, `Free Cloud`, `Balanced`, `High Accuracy`, `Custom`), fallback chains, and spend caps cleanly from **Settings → AI Providers / Model Routing / Fallback Configuration / Processing Budgets**.

---

## Verification, Demo & Benchmark Commands

```bash
# Runnable CLI Demo (end-to-end ingestion, physics/Z3, surgical addendum, exports)
apps/api/.venv/Scripts/python.exe scripts/run_demo.py

# Lint (Python compileall, TypeScript tsc, ESLint)
apps/api/.venv/Scripts/python.exe scripts/axiom.py lint

# Backend pytest suite (unit, integration, property-based Hypothesis, API contracts, security)
apps/api/.venv/Scripts/python.exe -m pytest apps/api/tests -v

# Frontend Vitest suite & production build
npm --prefix apps/web run test
npm --prefix apps/web run build

# Full-stack live Playwright E2E journey (FastAPI + Next.js production server)
apps/api/.venv/Scripts/python.exe scripts/verify_e2e_playwright.py

# Synthetic Benchmark & 21-Mutation Suite (never touches confidential data)
apps/api/.venv/Scripts/python.exe benchmarks/run_benchmark.py --suite all --seeds 42 101 --repeats 2
```

---

## Repository Structure

```
CAE/
├── apps/
│   ├── api/                 # FastAPI backend, Alembic migrations, AXIOM Core, HyperCore, pytest
│   └── web/                 # Next.js 15 App Router UI, design tokens, Vitest tests
├── benchmarks/              # Synthetic generators, 21 mutations, Baseline A/B, reports
├── docs/                    # ARCHITECTURE.md, ALGORITHMS.md, BENCHMARKS.md, SECURITY.md, DEMO.md
├── infrastructure/docker/   # Non-root hardened api.Dockerfile and web.Dockerfile
├── packages/                # Shared @axiom/contracts (OpenAPI TS) and @axiom/design-tokens
├── scripts/                 # axiom.py workflow CLI, dev.ps1, run_demo.py, verify_e2e_playwright.py
├── compose.yaml             # Reproducible local container stack (+ optional ollama profile)
└── compose.hosted.yaml      # Fail-closed production/hosted authentication override
```

See [ARCHITECTURE.md](docs/ARCHITECTURE.md), [ALGORITHMS.md](docs/ALGORITHMS.md), [AI_GATEWAY.md](docs/AI_GATEWAY.md), [COPILOT_ARCHITECTURE.md](docs/COPILOT_ARCHITECTURE.md), [COPILOT_TOOLS.md](docs/COPILOT_TOOLS.md), [COPILOT_CONTEXT_SYSTEM.md](docs/COPILOT_CONTEXT_SYSTEM.md), [COPILOT_SECURITY.md](docs/COPILOT_SECURITY.md), [SECURITY.md](docs/SECURITY.md), [BENCHMARKS.md](docs/BENCHMARKS.md), [DEMO.md](docs/DEMO.md), and [NOTES.md](NOTES.md).
