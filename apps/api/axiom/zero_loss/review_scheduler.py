"""Priority-heap information-debt scheduler with protected mandatory budget and anti-starvation."""

from __future__ import annotations

import heapq

from axiom.zero_loss.audit_models import (
    InformationDebtTask,
    SchedulerTaskStatus,
    SchedulerWeights,
)
from axiom.zero_loss.information_debt import compute_task_priority


class InformationDebtScheduler:
    """Min-heap (negated max-priority) scheduler preventing starvation and protecting mandatory checks."""

    def __init__(
        self,
        *,
        weights: SchedulerWeights | None = None,
        total_compute_budget: float = 20.0,
        protected_mandatory_fraction: float = 0.4,
    ) -> None:
        self._weights = weights or SchedulerWeights()
        self._total_budget = max(1.0, total_compute_budget)
        self._mandatory_reserved = self._total_budget * max(0.1, min(0.8, protected_mandatory_fraction))
        self._non_mandatory_budget = max(0.5, self._total_budget - self._mandatory_reserved)
        self._spent_mandatory = 0.0
        self._spent_non_mandatory = 0.0
        self._tasks: dict[str, InformationDebtTask] = {}
        self._heap: list[tuple[float, int, str]] = []
        self._seq = 0

    @property
    def remaining_total_budget(self) -> float:
        return max(0.0, self._total_budget - (self._spent_mandatory + self._spent_non_mandatory))

    def enqueue(self, task: InformationDebtTask) -> InformationDebtTask:
        score, rationale = compute_task_priority(task, weights=self._weights)
        scored = task.model_copy(update={"priority_score": score, "priority_rationale": rationale})
        self._tasks[scored.task_id] = scored
        self._seq += 1
        heapq.heappush(self._heap, (-score, self._seq, scored.task_id))
        return scored

    def _deps_satisfied(self, task: InformationDebtTask) -> bool:
        for dep_id in task.dependencies:
            dep = self._tasks.get(dep_id)
            if dep is not None and dep.status != SchedulerTaskStatus.RESOLVED:
                return False
        return True

    def pop_next_executable(self) -> InformationDebtTask | None:
        deferred: list[tuple[float, int, str]] = []
        chosen: InformationDebtTask | None = None

        while self._heap:
            neg_prio, seq, tid = heapq.heappop(self._heap)
            task = self._tasks.get(tid)
            if task is None or task.status != SchedulerTaskStatus.PENDING:
                continue

            if task.retry_count >= task.max_retries:
                self._tasks[tid] = task.model_copy(update={"status": SchedulerTaskStatus.MAX_RETRIES_EXHAUSTED})
                continue

            if not self._deps_satisfied(task):
                self._tasks[tid] = task.model_copy(update={"status": SchedulerTaskStatus.BLOCKED_BY_DEPENDENCY})
                continue

            # Protected mandatory budget check: non-mandatory work cannot steal reserved mandatory capacity!
            if not task.mandatory_review and (self._spent_non_mandatory + task.estimated_cost) > self._non_mandatory_budget:
                # Re-score vs remaining budget; if impossible within non-mandatory budget, mark SKIPPED_BUDGET
                self._tasks[tid] = task.model_copy(update={"status": SchedulerTaskStatus.SKIPPED_BUDGET})
                continue
            if task.mandatory_review and (self._spent_mandatory + self._spent_non_mandatory + task.estimated_cost) > self._total_budget:
                # Try one last emergency slice only if total exceeds budget
                self._tasks[tid] = task.model_copy(update={"status": SchedulerTaskStatus.SKIPPED_BUDGET})
                continue

            chosen = task.model_copy(update={"status": SchedulerTaskStatus.RUNNING})
            self._tasks[tid] = chosen
            if chosen.mandatory_review:
                self._spent_mandatory += chosen.estimated_cost
            else:
                self._spent_non_mandatory += chosen.estimated_cost
            break

        for item in deferred:
            heapq.heappush(self._heap, item)
        return chosen

    def complete_task(self, task_id: str, *, resolved: bool, can_retry: bool = True) -> None:
        task = self._tasks.get(task_id)
        if task is None:
            return
        if resolved:
            self._tasks[task_id] = task.model_copy(update={"status": SchedulerTaskStatus.RESOLVED})
            # Re-enable any blocked dependents
            for oid, other in list(self._tasks.items()):
                if other.status == SchedulerTaskStatus.BLOCKED_BY_DEPENDENCY and task_id in other.dependencies:
                    if self._deps_satisfied(other):
                        requeued = other.model_copy(update={"status": SchedulerTaskStatus.PENDING})
                        self.enqueue(requeued)
            return

        next_retry = task.retry_count + 1
        if not can_retry or next_retry >= task.max_retries:
            self._tasks[task_id] = task.model_copy(
                update={"retry_count": next_retry, "status": SchedulerTaskStatus.MAX_RETRIES_EXHAUSTED}
            )
            return

        updated = task.model_copy(
            update={
                "retry_count": next_retry,
                "status": SchedulerTaskStatus.PENDING,
                "age_iterations": task.age_iterations + 1,
            }
        )
        self.enqueue(updated)

    def age_pending_tasks(self) -> None:
        """Apply anti-starvation priority boost to all waiting tasks after each loop iteration."""
        to_requeue: list[InformationDebtTask] = []
        for tid, task in self._tasks.items():
            if task.status == SchedulerTaskStatus.PENDING:
                to_requeue.append(task.model_copy(update={"age_iterations": task.age_iterations + 1}))
        for task in to_requeue:
            self.enqueue(task)

    def has_actionable_tasks(self) -> bool:
        return any(t.status == SchedulerTaskStatus.PENDING for t in self._tasks.values())

    def all_tasks(self) -> list[InformationDebtTask]:
        return sorted(self._tasks.values(), key=lambda t: (-t.priority_score, t.task_id))
