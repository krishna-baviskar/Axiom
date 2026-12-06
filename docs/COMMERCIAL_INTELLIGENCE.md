# Commercial intelligence

[Documentation](README.md) · [Outputs](OUTPUT_COMPILER.md)

Commercial clauses are captured and persisted separately from engineering quantities. [Deadline tracking](../apps/api/axiom/compliance/deadline_tracker.py) identifies schedule event types and retains original wording and amended date/time when linked. [Condition parsing](../apps/api/axiom/compliance/condition_parser.py) and [evaluation](../apps/api/axiom/compliance/condition_evaluator.py) support structured alternatives and three-valued results. A manufacturer profile supplies context for evaluation. A missing profile can leave the outcome unknown even where the buyer's condition is clear.

The Compliance Center exposes conditions, eligibility, deadlines and [checklists](../apps/api/axiom/compliance/document_checklist.py). Confirm contractual consequences, dates, submission envelopes and exception wording directly against the evidence. The private regression verified selected amended schedule events. Complete financial coverage, executable interpretation of every alternative, and checklist completeness remain open. [Compliance tests](../apps/api/tests/test_phase8_compliance.py).
