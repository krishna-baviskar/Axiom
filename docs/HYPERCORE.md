# HyperCore

[Documentation](README.md) · [Execution diagram](SYSTEM_DESIGN.md#hypercore-execution) · [Benchmarks](BENCHMARKS.md)

The [execution engine](../apps/api/axiom/hypercore/execution_engine.py) creates a processing graph. [Task graph](../apps/api/axiom/hypercore/task_graph.py) and [scheduler](../apps/api/axiom/hypercore/scheduler.py) govern dependencies, dispatch and job outcomes. [Execution profiles](../apps/api/axiom/hypercore/execution_profiles.py) control resource and escalation choices across Fast, Balanced and Forensic. Processing records telemetry so users can see which paths were exercised.

| Mechanism | Tradeoff and source |
| --- | --- |
| Native parsing before selective raster OCR | Saves unnecessary raster/model work and relies on quality signals that can misjudge difficult layouts. [Adaptive OCR](../apps/api/axiom/hypercore/adaptive_ocr.py) |
| Scoped cache keys and versioning | Avoid recomputing eligible artifacts, while inputs and parser revisions must invalidate stale results. [Cache keys](../apps/api/axiom/hypercore/cache_keys.py) |
| Indexed retrieval and candidate blocking | Narrow the candidate set before expensive comparisons. Wrong blocking can miss candidates. [Candidate index](../apps/api/axiom/entities/candidate_index.py) |
| Incremental compilation | Reuse unaffected state and recompute impacted scopes when an addendum changes dependencies. [Dependency index](../apps/api/axiom/hypercore/dependency_index.py) · [Incremental compiler](../apps/api/axiom/hypercore/incremental_compiler.py) |
| Bounded use of providers | Policy, concurrency and budget constrain requests and retries. [Budget controller](../apps/api/axiom/hypercore/budget_controller.py) · [AI Gateway](AI_GATEWAY.md) |

Hash lookups are average constant-time per lookup in Python dictionaries, while hashing document bytes still costs a pass over those bytes. Candidate scoring costs depend on the size of the selected candidate sets. Published synthetic timing is tied to a particular run and fixture.
