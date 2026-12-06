# Testing

[Documentation](README.md) · [Setup](../QUICKSTART.md) · [Status ledger](IMPLEMENTATION_STATUS.md)

Run from the repository root. The frontend suites use the checked-in npm lockfile. Python tests need the dev dependencies. OCR tests use the intelligence extra.

```powershell
& apps/api/.venv/Scripts/python.exe -m pytest apps/api/tests -q -rs
npm.cmd --prefix apps/web run test
& apps/api/.venv/Scripts/python.exe scripts/axiom.py lint
```

For browser tests, build the frontend, ensure Playwright/Chromium is installed, and run the [browser harness](../scripts/verify_e2e_playwright.py) with its expected ports available. To preserve existing services, the documentation run used an isolated copy of the harness with alternate loopback ports and routed browser requests to its temporary API.

| Verification | Observed result |
| --- | --- |
| OCR/security, Phase 13 exports and Copilot suites, documentation pass | 24 passed, 2 warnings in 27.16 s |
| Frontend Vitest, documentation pass | 28 passed across 6 files in 12.47 s |
| Synthetic Playwright, documentation pass | 20-step user journey and hosted authentication passed |
| Full backend, previous output repair | 116 passed, 1 opt-in external AI integration skipped, 2 warnings in 308.07 s |
| Synthetic benchmark, documentation pass | Seed 42 quick suite. See [Benchmarks](BENCHMARKS.md) for measured output. |

[Backend tests](../apps/api/tests) cover ingestion, security, OCR, entities, amendments, Zero-Loss, engineering, compliance, AI adapters, Copilot, and export integration. [Frontend tests](../apps/web/tests) cover clients, workspace routes and UI states. [Mutation operators](../benchmarks/mutations) cover renaming, unit changes, rotations, missing pages, added amendments, incompatible conditions and exceptions. Dataset-specific results do not establish cross-document recall.
