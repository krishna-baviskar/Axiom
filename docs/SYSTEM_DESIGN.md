# System design and data flow

[Documentation](README.md) · [Architecture](ARCHITECTURE.md) · [Database ER diagram](DATA_MODEL.md)

Each diagram shows the principal data or control path. Implementation details and error branches are linked from the individual domain guides.

## System boundary

```mermaid
flowchart LR
N0["Next.js workspace"] -->     N1["FastAPI routes"] -->     N2["Domain services"] -->     N3["SQLAlchemy, SQLite and controlled storage"]
```

## Tender processing pipeline

```mermaid
flowchart LR
N0["Upload validation"] -->     N1["Canonical ingestion"] -->     N2["Requirement discovery"] -->     N3["Pump and authority resolution"] -->     N4["Zero-Loss investigation"] -->     N5["Engineering and compliance"] -->     N6["Export projections"]
```

## Canonical document representation

```mermaid
flowchart LR
N0["Document identity and digest"] -->     N1["Canonical fragments and tables"] -->     N2["Page, cell and region coordinates"] -->     N3["Evidence links"]
```

## Adaptive ingestion

```mermaid
flowchart LR
N0["Quality assessment"] -->     N1["Native parsing or raster preprocessing"] -->     N2["Selective OCR"] -->     N3["Confidence and coordinate mapping"] -->     N4["Canonical fragments and warnings"]
```

## Pump entity resolution

```mermaid
flowchart LR
N0["Tag, service and lifecycle signals"] -->     N1["Candidate blocking"] -->     N2["Compatible identity clustering"] -->     N3["Quantity reconciliation"] -->     N4["Requested supply projection"]
```

## Amendment authority

```mermaid
flowchart LR
N0["Original and revised provisions"] -->     N1["Event, tag or clause match"] -->     N2["Authority resolution"] -->     N3["Effective requirement"] -->     N4["Revision record"]
```

## Zero-Loss reconciliation

```mermaid
flowchart LR
N0["Requirement candidates"] -->     N1["Span alignment and ledger"] -->     N2["Uncovered or unsupported content"] -->     N3["Prioritized investigation"] -->     N4["Verified recovery or unresolved finding"]
```

## Double-entry evidence

```mermaid
flowchart LR
N0["Source fragments"] -->     N1["Evidence references"] -->     N2["Requirement claims"] -->     N3["Reverse evidence check"]
```

## Engineering proof

```mermaid
flowchart LR
N0["Effective evidence-backed requirement"] -->     N1["Pint and Decimal normalization"] -->     N2["Scope and operating-case checks"] -->     N3["Deterministic findings or Z3 core"]
```

## HyperCore execution

```mermaid
flowchart LR
N0["Processing profile"] -->     N1["Task DAG"] -->     N2["Bounded scheduler"] -->     N3["Versioned caches"] -->     N4["Job metrics and events"]
```

## Universal AI Gateway

```mermaid
flowchart LR
N0["Typed task request"] -->     N1["Privacy and budget checks"] -->     N2["Model routing and provider adapter"] -->     N3["Structured response validation"] -->     N4["Usage and diagnostics"]
```

## AXIOM Copilot

```mermaid
flowchart LR
N0["Verified workspace and page context"] -->     N1["Intent and tool plan"] -->     N2["Authorized queries and citations"] -->     N3["Answer verification"] -->     N4["Streamed response"]
```

## API request lifecycle

```mermaid
flowchart LR
N0["HTTP request"] -->     N1["Middleware and workspace policy"] -->     N2["FastAPI route and schema"] -->     N3["Domain service and repository"] -->     N4["Typed response or error"]
```

## Credential security

```mermaid
flowchart LR
N0["Provider settings write request"] -->     N1["Authorization and validation"] -->     N2["Backend encryption"] -->     N3["Scoped credential retrieval"] -->     N4["Provider adapter"]
```

## Local deployment

```mermaid
flowchart LR
N0["Browser on loopback"] -->     N1["Next.js on port 3000"] -->     N2["FastAPI on port 8000"] -->     N3["Local database and controlled storage"]
```
