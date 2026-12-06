"""Unsatisfiable core extraction with explicit distinction vs subset-minimal shrinking."""

from __future__ import annotations

from axiom.engineering.engineering_models import (
    ConflictCoreResult,
    CoreMinimalityKind,
    TrackedConstraint,
)
from axiom.engineering.solver_adapter import solve_tracked_constraints


def analyze_conflict_core(
    *,
    scope_id: str,
    constraints: list[TrackedConstraint],
    shrink_to_subset_minimal: bool = True,
) -> ConflictCoreResult:
    """Evaluate constraints with Z3 and shrink UNSAT core without mislabelling minimality."""
    outcome = solve_tracked_constraints(constraints)
    if outcome.is_satisfiable:
        return ConflictCoreResult(
            scope_id=scope_id,
            is_satisfiable=True,
            minimality_kind=CoreMinimalityKind.Z3_UNSAT_CORE,
            note="All tracked discrete and linear constraints in scope are jointly satisfiable.",
        )

    by_id = {c.assertion_id: c for c in constraints}
    core_ids = list(outcome.raw_unsat_core_ids)
    kind = CoreMinimalityKind.Z3_UNSAT_CORE
    note = "Raw unsatisfiable core emitted directly by Z3 (not proven minimum-cardinality)."

    if shrink_to_subset_minimal and len(core_ids) > 1:
        working = [by_id[aid] for aid in core_ids if aid in by_id]
        idx = 0
        while idx < len(working) and len(working) > 1:
            trial = working[:idx] + working[idx + 1 :]
            if not solve_tracked_constraints(trial).is_satisfiable:
                working = trial
            else:
                idx += 1
        core_ids = [c.assertion_id for c in working]
        kind = CoreMinimalityKind.SUBSET_MINIMAL_CONFLICT
        note = (
            "Subset-minimal conflicting set obtained via deletion-based shrinking over Z3 unsat_core "
            "(distinct from proven global minimum-cardinality conflict)."
        )

    matched = [by_id[aid] for aid in core_ids if aid in by_id]
    req_ids = list(dict.fromkeys(c.requirement_id for c in matched if c.requirement_id))
    descs = [c.description for c in matched]

    return ConflictCoreResult(
        scope_id=scope_id,
        is_satisfiable=False,
        minimality_kind=kind,
        conflicting_assertion_ids=core_ids,
        conflicting_requirement_ids=req_ids,
        descriptions=descs,
        note=note,
    )
