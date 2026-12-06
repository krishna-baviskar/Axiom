# Technology stack and attribution

[Documentation](README.md) · [Backend manifest](../apps/api/pyproject.toml) · [Frontend lockfile](../apps/web/package-lock.json)

Installed Python versions observed on the documentation workstation and representative frontend dependencies are listed below. Consult upstream license/notice files for exact redistribution terms, including dependencies and model artifacts. AXIOM has no added project license in this documentation change.

| Component | Version observed or declared | License | Integration |
| --- | --- | --- | --- |
| [FastAPI](https://fastapi.tiangolo.com/) | 0.139.0 observed | MIT | [Typed HTTP API](../apps/api/axiom/api) |
| [Uvicorn](https://www.uvicorn.org/) | 0.50.0 observed | BSD-3-Clause | [ASGI launcher](../scripts/dev.ps1) |
| [Next.js](https://nextjs.org/) and [React](https://react.dev/) | Declared `^15.3.3` and `^19.1.0` | MIT | [App Router workspace](../apps/web/app) |
| [TypeScript](https://www.typescriptlang.org/) | Declared `^5.8.3` | Apache-2.0 | [HTTP client and contracts](../packages/contracts) |
| [SQLite](https://sqlite.org/) | Runtime library | Public domain | [Local persistence and FTS](../apps/api/axiom/persistence) |
| [SQLAlchemy](https://www.sqlalchemy.org/) and [Alembic](https://alembic.sqlalchemy.org/) | 2.0.51 and 1.14.0 observed | MIT | [ORM](../apps/api/axiom/persistence) and [schema changes](../apps/api/migrations) |
| [PyMuPDF](https://pymupdf.readthedocs.io/) and [pdfplumber](https://github.com/jsvine/pdfplumber) | 2.2 and 0.11.11 observed | PyMuPDF AGPL-3.0 or commercial; pdfplumber MIT | [Text and tables](../apps/api/axiom/ingestion/pdf_parser.py) |
| [openpyxl](https://openpyxl.readthedocs.io/) | 3.1.5 observed | MIT | [Workbook parsing](../apps/api/axiom/ingestion/spreadsheet_parser.py) and [exports](../apps/api/axiom/exports/excel_export.py) |
| [RapidOCR](https://github.com/RapidAI/RapidOCR), [ONNX Runtime](https://onnxruntime.ai/), [OpenCV](https://opencv.org/) | 3.10.0, 1.32.0, headless 5.1.0.95 observed | Apache-2.0, MIT, Apache-2.0 plus third-party notices | [Raster OCR](../apps/api/axiom/ingestion/ocr_adapter.py) |
| [Pint](https://pint.readthedocs.io/) and [Z3](https://github.com/Z3Prover/z3) | 0.26.2 and 5.4.2.0 observed | BSD-3-Clause and MIT | [Units and constraint proof](../apps/api/axiom/engineering) |
| [NetworkX](https://networkx.org/) | 3.6.1 observed | BSD-3-Clause | [Graph and dependency modules](../apps/api/axiom/hypercore) |
| [cryptography](https://cryptography.io/) | 49.0.0 observed | Apache-2.0 or BSD-3-Clause | [Fernet credential handling](../apps/api/axiom/security/credentials.py) |
| [ReportLab](https://docs.reportlab.com/) | 4.4.10 observed | BSD license | [PDF flowables](../apps/api/axiom/exports/report_export.py) |
| [pytest](https://docs.pytest.org/), [Vitest](https://vitest.dev/), [Playwright](https://playwright.dev/) | pytest 8.4.2, Vitest 3.2.7, Playwright 1.61.0 observed | MIT, MIT, Apache-2.0 | [Backend tests](../apps/api/tests), [frontend tests](../apps/web/tests), [browser harness](../scripts/verify_e2e_playwright.py) |

The dependency choices support typed boundaries, local operation, and deterministic engineering checks. Provider model availability is separate from dependency installation. [Gateway](AI_GATEWAY.md) · [Design decisions](DESIGN_DECISIONS.md).
