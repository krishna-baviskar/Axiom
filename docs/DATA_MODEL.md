# Data model

[Documentation](README.md) · [System design](SYSTEM_DESIGN.md)

The [SQLAlchemy models](../apps/api/axiom/persistence/models.py) and [Alembic migrations](../apps/api/migrations/versions) define workspace ownership, document provenance, requirement revisions and Copilot storage.

```mermaid
erDiagram
    USER ||--o{ WORKSPACE_MEMBERSHIP : joins
    WORKSPACE ||--o{ WORKSPACE_MEMBERSHIP : grants
    WORKSPACE ||--o{ TENDER_PACK : owns
    TENDER_PACK ||--o{ DOCUMENT : includes
    TENDER_PACK ||--o{ PROCESSING_JOB : schedules
    PROCESSING_JOB ||--o{ PROCESSING_EVENT : emits
    DOCUMENT ||--o{ DOCUMENT_FRAGMENT : provides
    TENDER_PACK ||--o{ PUMP_ENTITY : groups
    TENDER_PACK ||--o{ REQUIREMENT : records
    PUMP_ENTITY o|--o{ REQUIREMENT : scopes
    REQUIREMENT ||--o{ EVIDENCE_REFERENCE : cites
    DOCUMENT_FRAGMENT ||--o{ EVIDENCE_REFERENCE : supports
    REQUIREMENT ||--o{ REQUIREMENT_REVISION : versions
    TENDER_PACK ||--o{ LEDGER_ENTRY : accounts
    TENDER_PACK ||--o{ EXPORT_ARTIFACT : produces
    WORKSPACE ||--o{ COPILOT_CONVERSATION : owns
    COPILOT_CONVERSATION ||--o{ COPILOT_MESSAGE : contains
    COPILOT_MESSAGE ||--o{ COPILOT_STREAM_EVENT : records
```

Core records use ID primary keys and indexed workspace/tender foreign keys. Fragments link to documents and evidence links to both fragment and requirement. Commercial conditions are represented within the requirement domain model. Revisions reference source documents and may reference a fragment. Findings, audit events, usage telemetry, profiles and other fields are described in the models. SQLite uses WAL and supports the FTS5 index used by retrieval. Database-ready exports support downstream analytic joins. The source schema and migration heads govern compatibility when transferring data. For deletion and retention behavior, see [Security](SECURITY.md) and [Privacy](PRIVACY.md).
