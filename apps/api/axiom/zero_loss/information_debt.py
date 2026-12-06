"""Information-debt task scoring and prioritization logic."""

from __future__ import annotations

from axiom.zero_loss.audit_models import InformationDebtTask, SchedulerWeights


def compute_task_priority(
    task: InformationDebtTask,
    *,
    weights: SchedulerWeights | None = None,
) -> tuple[float, str]:
    """Compute Priority = (risk * uncertainty * info_gain) / (cost + epsilon) plus mandatory & aging terms."""
    w = weights or SchedulerWeights()
    numerator = (
        (task.estimated_business_risk * w.risk_weight)
        * (task.uncertainty * w.uncertainty_weight)
        * (task.expected_information_gain * w.info_gain_weight)
    )
    denom = max(0.01, task.estimated_cost) + w.cost_epsilon
    base = numerator / denom
    mandatory_term = w.mandatory_boost if task.mandatory_review else 0.0
    aging_term = task.age_iterations * w.starvation_age_boost
    score = round(base + mandatory_term + aging_term, 6)
    rationale = (
        f"score={score:.4f} [risk={task.estimated_business_risk:.2f}*unc={task.uncertainty:.2f}*gain={task.expected_information_gain:.2f}"
        f"/(cost={task.estimated_cost:.2f}+{w.cost_epsilon}) + mand={mandatory_term:.1f} + age={aging_term:.2f}]"
    )
    return (score, rationale)
