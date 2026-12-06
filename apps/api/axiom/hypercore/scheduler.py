"""Dependency-aware DAG task scheduler with retries, cancellation, failure containment, and checkpoints."""

from __future__ import annotations

import time
from collections.abc import Callable
from concurrent.futures import Future, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from axiom.hypercore.budget_controller import (
    ExecutionCancelledError,
    HyperCoreBudgetController,
)
from axiom.hypercore.resource_controller import ResourceController
from axiom.hypercore.task_graph import TaskDependencyGraph, persist_snapshot_to_disk
from axiom.hypercore.task_models import TaskFailureInfo, TaskNode, TaskState


class HyperCoreScheduler:
    """Executes a TaskDependencyGraph safely under resource, budget, retry, and cancel constraints."""

    def __init__(
        self,
        *,
        resource_controller: ResourceController,
        budget_controller: HyperCoreBudgetController,
        checkpoint_path: Path | None = None,
    ) -> None:
        self._rc = resource_controller
        self._budget = budget_controller
        self._checkpoint_path = checkpoint_path

    def execute_graph(
        self,
        graph: TaskDependencyGraph,
        handlers: dict[str, Callable[[TaskNode], Any]],
    ) -> dict[str, Any]:
        """Run ready DAG nodes strictly respecting dependencies and persistence checkpoints."""
        results: dict[str, Any] = {}

        while True:
            self._budget.check_active(stage_name="scheduler_loop")
            ready = graph.ready_tasks()
            if not ready:
                break

            # Sort ready nodes so mandatory gates and lower-cost tasks dispatch first
            ready.sort(key=lambda n: (0 if n.is_mandatory_gate else 1, n.estimated_resource_cost, n.task_id))

            futures_by_id: dict[Future[Any], TaskNode] = {}
            for node in ready:
                self._budget.check_active(stage_name=node.stage_name)
                handler = handlers.get(node.task_id)
                if handler is None:
                    graph.mark_state(node.task_id, TaskState.SKIPPED, duration_ms=0.0)
                    continue

                node.processing_state = TaskState.RUNNING
                node.started_at = datetime.now(timezone.utc).isoformat()
                fut = self._rc.submit_bounded(
                    self._run_with_retries,
                    node,
                    handler,
                    is_heavy=node.is_heavy_ai_task,
                    estimated_memory_mb=node.estimated_memory_mb,
                )
                futures_by_id[fut] = node

            for fut in as_completed(futures_by_id):
                node = futures_by_id[fut]
                try:
                    out, duration_ms = fut.result()
                    results[node.task_id] = out
                    node.completed_at = datetime.now(timezone.utc).isoformat()
                    graph.mark_state(
                        node.task_id,
                        TaskState.COMPLETED,
                        result_ref=f"mem:{node.task_id}",
                        duration_ms=duration_ms,
                    )
                except ExecutionCancelledError:
                    graph.mark_state(node.task_id, TaskState.CANCELLED)
                    if self._checkpoint_path is not None:
                        persist_snapshot_to_disk(graph.to_snapshot(), self._checkpoint_path)
                    raise
                except Exception as exc:
                    node.processing_state = TaskState.FAILED
                    node.failure_info = TaskFailureInfo(
                        error_code=type(exc).__name__,
                        message=str(exc),
                        retry_count=node.retry_count,
                        recoverable=False,
                    )
                    # Mark transitive dependents SKIPPED so downstream stages don't hang or run unsafely
                    for dep_tid in graph.affected_descendants([node.task_id]):
                        if dep_tid != node.task_id:
                            graph.mark_state(dep_tid, TaskState.SKIPPED)
                finally:
                    if self._checkpoint_path is not None:
                        persist_snapshot_to_disk(graph.to_snapshot(), self._checkpoint_path)

        return results

    def _run_with_retries(
        self,
        node: TaskNode,
        handler: Callable[[TaskNode], Any],
    ) -> tuple[Any, float]:
        t0 = time.perf_counter()
        attempts_allowed = 1 + max(0, min(node.max_retries, self._budget.max_retries_per_task))
        last_exc: Exception | None = None
        for attempt in range(attempts_allowed):
            self._budget.check_active(stage_name=node.stage_name)
            try:
                if node.is_heavy_ai_task:
                    with self._rc.heavy_local_model_slot():
                        res = handler(node)
                else:
                    res = handler(node)
                return res, round((time.perf_counter() - t0) * 1000.0, 2)
            except ExecutionCancelledError:
                raise
            except Exception as exc:
                last_exc = exc
                node.retry_count = attempt + 1
                if attempt + 1 >= attempts_allowed:
                    break
        assert last_exc is not None
        raise last_exc
