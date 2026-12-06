"""Z3 SMT solver adapter with explicit assertion tracking for linear, integer, and discrete checks."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

import z3

from axiom.engineering.engineering_models import TrackedConstraint


@dataclass(slots=True)
class SolverOutcome:
    is_satisfiable: bool
    raw_unsat_core_ids: list[str] = field(default_factory=list)
    model_values: dict[str, str] = field(default_factory=dict)


def _encode_constraint(
    c: TrackedConstraint,
    real_vars: dict[str, z3.ArithRef],
    int_vars: dict[str, z3.ArithRef],
    str_vars: dict[str, z3.SeqRef],
) -> z3.BoolRef | None:
    if c.predicate_kind in {"qty_nonneg", "qty_sum"} or "__qty_" in c.variable_name:
        if c.variable_name not in int_vars:
            int_vars[c.variable_name] = z3.Int(c.variable_name)
        var = int_vars[c.variable_name]
        if c.predicate_kind == "qty_nonneg":
            return var >= int(c.rhs_value or 0)
        if c.predicate_kind == "qty_sum" and c.secondary_var and c.group_key:
            s_var = int_vars.setdefault(c.secondary_var, z3.Int(c.secondary_var))
            t_var = int_vars.setdefault(c.group_key, z3.Int(c.group_key))
            return (var + s_var) == t_var
        if c.predicate_kind == "bounds_eq" and c.rhs_value is not None:
            return var == int(round(float(c.rhs_value)))
        return None

    if c.predicate_kind == "exclusive_value" and isinstance(c.rhs_value, str):
        sv = str_vars.setdefault(c.variable_name, z3.String(c.variable_name))
        return sv == z3.StringVal(c.rhs_value)

    if isinstance(c.rhs_value, (int, float, Decimal)):
        rv = real_vars.setdefault(c.variable_name, z3.Real(c.variable_name))
        val = z3.RealVal(str(c.rhs_value))
        if c.predicate_kind == "bounds_gte":
            return rv >= val
        if c.predicate_kind == "bounds_lte":
            return rv <= val
        if c.predicate_kind == "bounds_gt":
            return rv > val
        if c.predicate_kind == "bounds_lt":
            return rv < val
        if c.predicate_kind == "bounds_neq":
            return rv != val
        if c.predicate_kind == "bounds_eq":
            return rv == val
    return None


def solve_tracked_constraints(constraints: list[TrackedConstraint]) -> SolverOutcome:
    """Solve tracked linear/integer/discrete assertions via Z3 and extract raw unsat core on UNSAT."""
    if not constraints:
        return SolverOutcome(is_satisfiable=True)

    solver = z3.Solver()
    solver.set(unsat_core=True)

    real_vars: dict[str, z3.ArithRef] = {}
    int_vars: dict[str, z3.ArithRef] = {}
    str_vars: dict[str, z3.SeqRef] = {}

    for c in constraints:
        expr = _encode_constraint(c, real_vars, int_vars, str_vars)
        if expr is not None:
            solver.assert_and_track(expr, c.assertion_id)

    status = solver.check()
    if status == z3.sat:
        mdl = solver.model()
        vals: dict[str, str] = {}
        for name, ref in [*real_vars.items(), *int_vars.items()]:
            vals[name] = str(mdl.eval(ref, model_completion=True))
        return SolverOutcome(is_satisfiable=True, model_values=vals)

    if status == z3.unsat:
        core_ids = [str(sym) for sym in solver.unsat_core()]
        return SolverOutcome(is_satisfiable=False, raw_unsat_core_ids=core_ids)

    return SolverOutcome(is_satisfiable=True)
