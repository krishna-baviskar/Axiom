# Engineering proof engine

[Documentation](README.md) · [Diagrams](SYSTEM_DESIGN.md#engineering-proof)

[run_engineering_validation](../apps/api/axiom/engineering/validation_pipeline.py) orchestrates hydraulic, mechanical, electrical, quantity and constraint checks. [Normalization](../apps/api/axiom/engineering/normalization.py) uses Pint and Decimal where engineering units are compatible. For density in kg/m³, flow in m³/s and head in m, hydraulic power in kW is `rho × g × Q × H / 1000`. Shaft power additionally requires an applicable efficiency. NPSH and motor findings depend on their source inputs and operating assumptions.

[compile_scope_constraints](../apps/api/axiom/engineering/constraints.py) screens for effective engineering records, supporting evidence, compatible units, operating condition and applicability. Commercial clauses take the separate compliance path. [Solver adapter](../apps/api/axiom/engineering/solver_adapter.py) tracks assertions with Z3. [Conflict core](../apps/api/axiom/engineering/conflict_core.py) shrinks an unsatisfiable core by deletion to a subset-minimal set. That procedure does not promise a universally smallest core.

The UI distinguishes definite contradictions, advisory findings and missing inputs. [Counterfactual calculations](../apps/api/axiom/engineering/counterfactual.py) are isolated from extracted tender facts. Even when supported constraints are satisfiable, final selection needs confirmed duty conditions, manufacturer curves, mechanical and materials review, and engineering judgment. [Proof tests](../apps/api/tests/test_phase7_engineering_proofs.py).
