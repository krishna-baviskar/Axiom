# Design decisions

[Documentation](README.md) · [Architecture](ARCHITECTURE.md) · [Roadmap](ROADMAP.md)

| Context and decision | Alternatives considered for evaluation | Benefit and tradeoff |
| --- | --- | --- |
| Procurement needs entities, quantities and effective clauses, so use a domain compiler | Flat extraction or free-form summaries | Domain records support reconciliation and querying and require maintenance as formats evolve. |
| Deploy a modular monolith | Independently deployed services | Shared transactions and simpler local operation, with a shared process and deployment boundary. |
| Mix deterministic rules with grounded optional AI | Rules exclusively or model-only extraction | Reproducible common patterns and semantic flexibility, with provider availability and verification costs. |
| Retain evidence, raw observations and separate calculations | Store only interpreted values | Traceability and correction, with more storage and linkage work. |
| Resolve document authority after extraction | Rewrite source facts in place | Original clauses and amendments remain auditable, though difficult scope matches need review. |
| Keep deterministic engineering and scope solver variables | Let a model infer feasibility or group only by category | Repeatability and narrower contradictions. Incomplete inputs constrain what can be proven. |
| Use local defaults and a common AI gateway | Send all pages to one endpoint | Operator control and routing flexibility, with explicit consent and adapter maintenance. |
| Track fragment accounting separately from recall | A single confidence or accuracy score | Visible uncertainty and more honest evaluation, with multiple quality measures. |
| Version caches and scope invalidation | Recompute every job or reuse unversioned artifacts | Reuse when compatible, at the cost of maintaining dependency and version keys. |
| Count reconciled supply scope | Sum every pump mention | Avoids existing/removal double counting. Ambiguous lifecycle still needs review. |
| Use typed Copilot data access for structured answers | Retrieval-only Q&A | Reproducible aggregation with domain-tool maintenance. |
| Plan a canonical output snapshot | Maintain multiple read-time views indefinitely | Shared review and revision semantics. Snapshot migration and parity checks remain future work. |

The alternatives describe engineering tradeoffs for evaluation, not a historical record of every decision discussion.
