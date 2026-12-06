# Technical interview guide

[Documentation](README.md) · [Decision record](DESIGN_DECISIONS.md) · [Evaluator guide](EVALUATOR_GUIDE.md)

| Question | Grounded answer |
| --- | --- |
| Why this problem? | Pump tenders mix supply, engineering and contract obligations. Scope errors, amended values and missing qualifiers can have quotation consequences. |
| What distinguishes AXIOM? | It keeps a domain-specific representation of pump entities, lifecycle and revisions, and accounts for evidence and uncovered text before presenting findings. [Architecture](ARCHITECTURE.md) |
| Why FastAPI and Next.js? | Typed API models feed an interactive workspace while the backend keeps domain logic independent of UI concerns. The monolith simplifies local setup and transactions. |
| How does OCR work? | Native parse quality drives raster work. RapidOCR with ONNX returns lines, bounding coordinates and confidence, which the adapter maps back. [Document intelligence](DOCUMENT_INTELLIGENCE.md) |
| How do IDs and quantities reconcile? | Blocking uses candidate descriptions, tags and context. Lifecycle and evidence govern whether a quantity counts toward supply. Conflicting signals can remain unresolved. |
| How do amendments apply? | Effective values are selected with scoped original/revised evidence and stored with source-linked history. A date event kind helps prevent unrelated clauses from receiving an amendment. |
| What is conservation and double entry? | Fragment dispositions and requirement-to-evidence links provide checks on uncovered text and unsupported claims. Coverage is not perfect recall. |
| Why residual and reverse review? | Residual review looks at uncovered spans. Reconstruction compares structured meaning against source qualifiers and detects specific loss modes. [Zero-Loss](ZERO_LOSS_ENGINE.md) |
| How do priorities and optimization work? | Weighted risk, uncertainty and gain compete with estimated cost, then receive mandatory and aging boosts. HyperCore uses scoped caches, targeted invalidation and bounded scheduling. |
| Why deterministic calculations and Z3? | Unit conversions and physical rules are repeatable. Z3 supplies tracked cores for compatible contradictory assertions. Domain checks decide which quantities may enter the solver. [Engineering](ENGINEERING_PROOF_ENGINE.md) |
| How do you limit unsupported answers? | Validate source links, apply typed tools, constrain provider calls and expose missing inputs. These checks cannot establish complete recall. |
| How are credentials and documents protected? | Local rules paths, staged validation, workspace roles, session protections, encrypted backend credentials and controlled cloud routing define the boundary. [Privacy](PRIVACY.md) |
| Why multiple providers? | Routing lets the operator choose privacy, capability and budget tradeoffs by task while services use one policy boundary. |
| How does Copilot obtain totals? | Structured queries for exact filtered quantities, document retrieval for context, then citations and answer verification. [Copilot](COPILOT_ARCHITECTURE.md) |
| How did you test generalization? | Synthetic mutations exercise specific alterations, comparison methods and expected behavior. Private regression checks selected independently confirmed facts. |
| What would you improve? | Better scan/table interpretation, measured eligibility recall, stronger canonical snapshot parity and validation against manufacturer curves. [Roadmap](ROADMAP.md) |

Distinguish AXIOM's domain integration from algorithms and libraries it uses, particularly OCR, Z3, Pint, FastAPI, and Next.js.
