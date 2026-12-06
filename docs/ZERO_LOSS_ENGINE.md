# Zero-Loss engine

[Documentation](README.md) · [Algorithms](ALGORITHMS.md) · [Diagrams](SYSTEM_DESIGN.md#zero-loss-reconciliation)

| Mechanism | Implementation and boundary |
| --- | --- |
| Conservation of Requirements | [Conservation ledger](../apps/api/axiom/zero_loss/conservation_ledger.py) assigns dispositions for technical/commercial claims, supporting evidence, duplicates, superseded material, justified exclusions and unresolved content. The ledger is accountable over identified fragments. |
| Residual Semantic Extraction | [Span alignment](../apps/api/axiom/zero_loss/span_alignment.py) identifies supported text ranges. [Residual extraction](../apps/api/axiom/zero_loss/residual_extractor.py) re-examines uncovered spans with source context. Verified recovered candidates can update accounting. |
| Double-entry accounting | [Source accounting](../apps/api/axiom/zero_loss/source_accounting.py) and [requirement accounting](../apps/api/axiom/zero_loss/requirement_accounting.py) track unrepresented source and unsupported claims in opposite directions. |
| Reverse reconstruction | [Reverse compiler](../apps/api/axiom/zero_loss/reverse_compiler.py) reconstructs a structured claim. [Semantic difference](../apps/api/axiom/zero_loss/semantic_difference.py) checks qualifiers, operators, modals, scope and related signals. These comparisons have bounded semantic coverage. |
| Information debt | [compute_task_priority](../apps/api/axiom/zero_loss/information_debt.py) multiplies weighted risk, uncertainty and expected information gain and divides by `max(0.01, estimated_cost) + epsilon`. Mandatory and aging boosts are added. [Review scheduler](../apps/api/axiom/zero_loss/review_scheduler.py) prioritizes review under configured budgets. |
| Investigation | [Investigation loop](../apps/api/axiom/zero_loss/investigation_loop.py) performs bounded recovery and verification. Limits on iterations, available work and budget can leave explicit unresolved tasks. |

**Synthetic example.** “Supply two pumps with 40 m head. Submit the curve unless an approved equivalent is already on file.” A first pass could link the count and head while leaving the conditional submission sentence unaccounted. The residual pass has a reason to investigate that range, and reverse reconstruction can flag loss of the exception. Review the captured span and the resulting disposition before interpreting the coverage metric.

See [Zero-Loss tests](../apps/api/tests/test_phase6_zero_loss.py), [mutation methodology](BENCHMARKS.md), and the [output verification report](OUTPUT_QUALITY_REPORT.md).
