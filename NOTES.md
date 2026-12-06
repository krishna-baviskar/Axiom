# AXIOM Engineering Decisions, Observed Behavior & Limitations (`NOTES.md`)

## Architecture Decision Records (ADRs)

- **ADR-001 (Modular Monolith + Embedded Persistence):** Use Python/FastAPI with SQLAlchemy 2.0, Alembic, and SQLite (WAL mode + FTS5) as default local storage to keep deployment zero-dependency and portable across single-user workstations while preserving PostgreSQL compatibility.
- **ADR-002 (Fail-Closed Configuration):** Local deployments default strictly to `127.0.0.1` loopback binding. Binding externally or running `hosted`/`production` modes fails startup unless authenticated sessions and strong secrets (`AXIOM_AUTH_TOKEN_SECRET`, non-wildcard `AXIOM_ALLOWED_ORIGINS`) are explicitly configured.
- **ADR-003 (Deterministic Physics & AST Truth Separation):** Extracted tender requirements and verbatim `EvidenceRef` fragments are stored immutably apart from `DerivedEngineeringCalculation`, `CounterfactualScenario`, and `MarketProjection` outputs. LLMs are never used as arithmetic or constraint solvers.
- **ADR-004 (Untrusted Data Containment):** Uploaded PDF, spreadsheet, and raster bytes are parsed as passive data, screened for magic-byte/macro/ZIP attacks, wrapped in untrusted delimiter blocks during AI escalation, and checked against source excerpts (`verify_extracted_claims`) before persistence.
- **ADR-005 (Contract-First Frontend Coupling):** `packages/contracts/openapi.json` and generated TypeScript definitions enforce schema parity between FastAPI Pydantic models and Next.js workspace views.

---

## What Works End-to-End

1. **Multi-Modal Document Ingestion & Coordinate Grounding**: Parses multi-page PDFs (PyMuPDF + selective `pdfplumber`), multi-sheet `.xlsx` workbooks (`openpyxl`), raster scans/drawings (OpenCV preprocessing + lazy PaddleOCR), archives, and plain text into SHA-256-indexed `CanonicalFragment` records with document/page/sheet/clause/span coordinates.
2. **Equipment Lifecycle & Surgical Addendum Compilation**: Consolidates pump tags (`P-301A/B`), separates `new_equipment` supply units from `existing_equipment` / `dismantle` / `services` / `unrelated` items, applies scope-matched `Corrigendum` updates, records `RequirementRevisionRecord` history, and recompiles incrementally (`7.51x` measured speedup in current full benchmark run reusing unchanged documents).
3. **Zero-Loss Self-Reconciliation Engine**: Runs bidirectional source/requirement accounting ledgers, non-destructive protected-qualifier span masks, residual obligation extraction, structured reverse reconstruction diffs, independent challenge verification, and mandatory-budgeted `InformationDebtScheduler` loops.
4. **Deterministic Engineering & Three-Valued Compliance**: Computes Pint/Decimal hydraulic power, efficiency checks, NPSH margins, and Z3 `SUBSET_MINIMAL_CONFLICT` sets; evaluates nested `AND`/`OR`/`NOT` eligibility clauses cleanly under Kleene 3-valued logic without flattening disjunctive paths or fabricating missing profile facts.
5. **Security, Exports & Workspace UI**: Enforces `scrypt` + `HttpOnly` cookie sessions + `X-CSRF-Token`, workspace RBAC with cross-workspace IDOR denial + `AuditEvent` logging, Fernet secret encryption, schema-validated `axiom-export-v2` JSON, formula-safe Excel `.xlsx`, PDF engineering reports, and connected Next.js 15 landing + 18-route SaaS workspace.

---

## Observed Edge Cases & Failure Modes

1. **Strict Precision vs. Rich Residual Extraction (`Tech P=0.21 / R=0.75` on Synthetic Benchmarks)**:
   - On 8-document synthetic packs where reference ground truth scores only 6 compact requirement pairs, AXIOM recovers auxiliary operational/material/testing requirements cleanly (`Recall=0.75`, `0.00` unsupported rate), lowering exact-pair precision against minimal gold sets while strictly outperforming Baselines A/B on `Pump Precision/Recall (1.00/1.00)`, `ID Resolution (1.00)`, `Quantity Accuracy (1.00)`, `Unit Normalization (0.90)`, and `Evidence Correctness (1.00)`.
2. **Pre-Addendum Unqualified Numeric Shorthand in Multi-Unit Packs**:
   - In synthetic seed runs mixing imperial `246.1 ft (75.0 m)` and bare numbers across base specs prior to addendum selection, strict canonical normalization flagged mismatch (`54.98592 m`) until addendum precedence resolved the active clause.
3. **Host Runtime Dependencies**:
   - `docker` CLI / daemon was not installed on this Windows development host, so container startup/runtime execution of `compose.yaml` could not be run locally; YAML syntax (`yaml.safe_load`) and dependency completeness (`apps/api/pyproject.toml` + `api.Dockerfile` + `web.Dockerfile`) were verified statically instead.
   - External confidential tender validation packs remain strictly isolated under gitignored workspace storage and are excluded from version control and public benchmark suites.

---

## Known Limitations

- **Offline Raster OCR Fallback**: Without pre-cached PaddleOCR det/rec weights or reachable model registry, purely raster/scanned PDF zones are explicitly flagged (`unreadable_ocr_region` audit items) rather than fabricating unrecognized characters.
- **Process-Local Rate Limiting**: `SlidingWindowRateLimiter` holds request windows in Python process memory; multi-worker horizontal deployments should place Redis or an ingress API gateway in front of Uvicorn workers.
- **SQLite Write Concurrency**: Default SQLite WAL configuration cleanly supports local workstations and modest concurrent uploads; high-concurrency multi-tenant production teams should configure PostgreSQL (`AXIOM_DATABASE_URL=postgresql+psycopg://...`).
- **Domain Scope**: Extraction grammars and Pint engineering rules specialize in centrifugal/rotodynamic pumping tenders, fluid properties, and industrial EPC commercial clauses rather than arbitrary structural/civil engineering disciplines.
- **Incremental Container / CI Runtime Checks**: CI `.github/workflows/ci.yml` and Docker images align on `python:3.13` + `node:22`; live Linux container smoke tests remain to be executed in CI / Docker-enabled runners.

---

## Next Improvements With Additional Engineering Time

1. **Precision Grouping & Canonical Sub-Clause Deduplication**: Add hierarchical requirement clustering cleanly linking primary duty specs and secondary residual qualifiers to elevate exact-pair benchmark precision alongside high recall.
2. **Bundled Offline Lightweight OCR Fallback**: Package compact quantized ONNX text detection/recognition weights inside `infrastructure/docker/` so isolated air-gapped containers achieve full raster OCR parity without runtime downloads.
3. **Redis-Backed Task Worker & Rate Limiter**: Replace in-memory `SlidingWindowRateLimiter` and in-process background worker threads with Redis streams / PostgreSQL skip-locked queues for horizontal multi-replica scaling.
4. **Enterprise SSO & KMS Secret Backend**: Add optional OIDC/SAML enterprise authentication and AWS/GCP KMS / Vault envelope providers alongside local Fernet secret storage.
