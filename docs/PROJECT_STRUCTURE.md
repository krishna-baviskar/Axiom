# Repository structure

[Documentation](README.md) · [Architecture](ARCHITECTURE.md)

```text
apps/api/                 FastAPI service, migrations and backend tests
  axiom/                  Domain modules, API, persistence and runtime integrations
  migrations/             Alembic revisions
  tests/                  Unit, integration, security, OCR and regression tests
apps/web/                 Next.js App Router, feature components and UI tests
packages/contracts/       OpenAPI artifact and generated TypeScript contracts
benchmarks/               Synthetic generators, mutations, comparators and reports
synthetic-fixtures/       Safe trial inputs and fixture instructions
scripts/                  Startup, migration, benchmark, demo and browser workflows
infrastructure/docker/    API and frontend image definitions
docs/                     Operating, architecture and evaluator documentation
compose.yaml              Local Docker configuration
compose.hosted.yaml       Authenticated deployment override
```

| Source | Responsibility |
| --- | --- |
| [API package](../apps/api/axiom/api) | Router registration, request schemas, endpoint policy and public projections |
| [Ingestion](../apps/api/axiom/ingestion) and [documents](../apps/api/axiom/documents) | Safe intake, parsing, source coordinates, canonical fragments |
| [Extraction](../apps/api/axiom/intelligence), [entities](../apps/api/axiom/entities), [authority](../apps/api/axiom/authority) | Produce evidence-linked claims, reconcile pump identities and effective values |
| [Zero-Loss](../apps/api/axiom/zero_loss), [engineering](../apps/api/axiom/engineering), [compliance](../apps/api/axiom/compliance) | Account for source content, prove compatible constraints, evaluate commercial obligations |
| [HyperCore](../apps/api/axiom/hypercore), [providers](../apps/api/axiom/providers), [Copilot](../apps/api/axiom/copilot) | Schedule work, route authorized model calls and answer workspace questions |
| [Persistence](../apps/api/axiom/persistence), [security](../apps/api/axiom/security), [exports](../apps/api/axiom/exports) | Store records, enforce access and produce deliverables |
| [Workspace features](../apps/web/features) and [API client](../apps/web/lib/api-client.ts) | User routes, dashboard controls, evidence views and HTTP integration |

See [Document intelligence](DOCUMENT_INTELLIGENCE.md) and [Algorithms](ALGORITHMS.md) for entry points and error handling.
