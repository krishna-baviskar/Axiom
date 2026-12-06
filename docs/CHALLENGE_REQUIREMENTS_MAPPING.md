# Challenge requirements mapping

[Documentation](README.md) · [Evaluator guide](EVALUATOR_GUIDE.md)

This matrix paraphrases acceptance concerns without reproducing the confidential assessment material.

| Requirement | Implementation | User-facing feature | Verification and status |
| --- | --- | --- | --- |
| Ingest varied documents | [Ingestion pipeline](../apps/api/axiom/ingestion/pipeline.py) | Upload and processing | PDF, workbook and raster paths exercised. Symbol and geometry fidelity remain partial. |
| Identify requested pumps and quantities | [Entity modules](../apps/api/axiom/entities) | Pump Explorer | Private group, tag and quantity reference passed. |
| Extract standard and unusual technical fields | [Intelligence modules](../apps/api/axiom/intelligence) | Pump detail and exports | Synthetic and private smoke coverage. Full recall remains provisional. |
| Capture commercial and critical conditions | [Compliance](../apps/api/axiom/compliance) | Compliance Center and checklist | Selected amended dates verified. Complete eligibility and contractual coverage remain partial. |
| Resolve missing and inconsistent specifications | [Zero-Loss](../apps/api/axiom/zero_loss) and [engineering](../apps/api/axiom/engineering) | Auditor, Clarifications, Engineering | Defined recovery and contradiction cases tested. Unresolved and advisory findings require review. |
| Generalize across template and value changes | [Mutation suite](../benchmarks/mutations) | Processing workflow | Synthetic mutations exercise named invariants, with fixture-bound metrics. |
| Guide a non-programmer | [Frontend features](../apps/web/features) | Dashboard and navigable workspace | Synthetic browser flow exercised. No reported usability study. |
| Structured output and integration | [Exports](../apps/api/axiom/exports) | PDF, Excel, JSON | API and download paths tested. Warehouse projections permit downstream joins; canonical parity remains open. |
| Evidence traceability | [Evidence persistence](../apps/api/axiom/persistence/models.py) | Evidence Explorer | Source links verified in tests and selected live outputs. |
| Additional mechanisms | [HyperCore](HYPERCORE.md), [Zero-Loss](ZERO_LOSS_ENGINE.md), [Copilot](COPILOT_ARCHITECTURE.md) | Processing monitor, auditor and assistant | Implemented mechanisms with limits tracked in [status](IMPLEMENTATION_STATUS.md). |
