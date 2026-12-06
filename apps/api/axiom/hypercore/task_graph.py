"""Directed dependency task graph with topological ordering, invalidation propagation, and safe checkpoint recovery."""

from __future__ import annotations

import hashlib
import json
from collections import deque
from pathlib import Path
from typing import Iterable

from axiom.hypercore.task_models import TaskGraphSnapshot, TaskNode, TaskState


class CyclicTaskGraphError(ValueError):
    """Raised when task dependencies introduce a cycle."""


class TaskDependencyGraph:
    """Directed acyclic dependency graph over HyperCore processing tasks."""

    def __init__(
        self,
        *,
        job_id: str,
        tender_pack_id: str,
        workspace_id: str,
        profile_name: str = "balanced",
        config_version: str = "hypercore-v1",
    ) -> None:
        self.job_id = job_id
        self.tender_pack_id = tender_pack_id
        self.workspace_id = workspace_id
        self.profile_name = profile_name
        self.config_version = config_version
        self._nodes: dict[str, TaskNode] = {}

    @staticmethod
    def stable_task_id(*parts: str) -> str:
        raw = "|".join(parts)
        return f"task_{hashlib.sha256(raw.encode('utf-8')).hexdigest()[:16]}"

    def add_task(self, node: TaskNode) -> TaskNode:
        self._nodes[node.task_id] = node
        return node

    def get(self, task_id: str) -> TaskNode | None:
        return self._nodes.get(task_id)

    def all_nodes(self) -> list[TaskNode]:
        return list(self._nodes.values())

    def topological_order(self) -> list[str]:
        in_degree: dict[str, int] = {tid: 0 for tid in self._nodes}
        children: dict[str, list[str]] = {tid: [] for tid in self._nodes}
        for tid, node in self._nodes.items():
            for dep in node.dependency_ids:
                if dep not in self._nodes:
                    raise KeyError(f"Task '{tid}' depends on unknown task '{dep}'.")
                in_degree[tid] += 1
                children[dep].append(tid)

        queue: deque[str] = deque(sorted(tid for tid, deg in in_degree.items() if deg == 0))
        order: list[str] = []
        while queue:
            cur = queue.popleft()
            order.append(cur)
            for nxt in sorted(children[cur]):
                in_degree[nxt] -= 1
                if in_degree[nxt] == 0:
                    queue.append(nxt)

        if len(order) != len(self._nodes):
            raise CyclicTaskGraphError("HyperCore task graph contains a dependency cycle.")
        return order

    def ready_tasks(self) -> list[TaskNode]:
        """Return tasks whose dependencies have ALL completed cleanly."""
        ready: list[TaskNode] = []
        for tid in self.topological_order():
            node = self._nodes[tid]
            if node.processing_state not in {TaskState.PENDING, TaskState.READY}:
                continue
            deps_done = all(
                self._nodes[dep].processing_state == TaskState.COMPLETED
                for dep in node.dependency_ids
            )
            if deps_done:
                node.processing_state = TaskState.READY
                ready.append(node)
        return ready

    def affected_descendants(self, seed_task_ids: Iterable[str]) -> list[str]:
        """Return all transitive downstream dependent task IDs including seeds in topological order."""
        children: dict[str, list[str]] = {tid: [] for tid in self._nodes}
        for tid, node in self._nodes.items():
            for dep in node.dependency_ids:
                if dep in children:
                    children[dep].append(tid)

        visited: set[str] = set()
        queue: deque[str] = deque(tid for tid in seed_task_ids if tid in self._nodes)
        while queue:
            cur = queue.popleft()
            if cur in visited:
                continue
            visited.add(cur)
            for ch in children.get(cur, []):
                if ch not in visited:
                    queue.append(ch)
        return [tid for tid in self.topological_order() if tid in visited]

    def mark_state(
        self,
        task_id: str,
        state: TaskState,
        *,
        result_ref: str | None = None,
        duration_ms: float | None = None,
    ) -> None:
        node = self._nodes[task_id]
        node.processing_state = state
        if result_ref is not None:
            node.result_ref = result_ref
        if duration_ms is not None:
            node.duration_ms = duration_ms
        if state == TaskState.CANCELLED:
            node.cancellation_state = True

    def to_snapshot(self, *, recovered: bool = False) -> TaskGraphSnapshot:
        order = self.topological_order()
        states = {n.processing_state for n in self._nodes.values()}
        overall = TaskState.COMPLETED
        if TaskState.CANCELLED in states:
            overall = TaskState.CANCELLED
        elif TaskState.FAILED in states:
            overall = TaskState.FAILED
        elif TaskState.RUNNING in states:
            overall = TaskState.RUNNING
        elif states & {TaskState.PENDING, TaskState.READY}:
            overall = TaskState.PENDING
        return TaskGraphSnapshot(
            job_id=self.job_id,
            tender_pack_id=self.tender_pack_id,
            workspace_id=self.workspace_id,
            profile_name=self.profile_name,
            config_version=self.config_version,
            overall_state=overall,
            tasks={k: v.model_copy(deep=True) for k, v in self._nodes.items()},
            execution_order=order,
            recovered_from_checkpoint=recovered,
        )

    @classmethod
    def recover_from_snapshot(
        cls,
        snapshot: TaskGraphSnapshot,
        *,
        current_input_hashes_by_task: dict[str, dict[str, str]] | None = None,
        current_config_version: str | None = None,
    ) -> "TaskDependencyGraph":
        """Safely recover an interrupted job graph, preserving completed unchanged nodes & resetting running/failed nodes."""
        graph = cls(
            job_id=snapshot.job_id,
            tender_pack_id=snapshot.tender_pack_id,
            workspace_id=snapshot.workspace_id,
            profile_name=snapshot.profile_name,
            config_version=current_config_version or snapshot.config_version,
        )
        cfg_changed = (
            current_config_version is not None and current_config_version != snapshot.config_version
        )

        # Clone nodes first
        for tid, raw_node in snapshot.tasks.items():
            node = raw_node.model_copy(deep=True)
            if node.processing_state in {TaskState.RUNNING, TaskState.READY, TaskState.FAILED, TaskState.CANCELLED}:
                node.processing_state = TaskState.PENDING
                node.cancellation_state = False
            if cfg_changed:
                node.processing_state = TaskState.PENDING
                node.config_version = current_config_version or node.config_version
            elif current_input_hashes_by_task and tid in current_input_hashes_by_task:
                if current_input_hashes_by_task[tid] != node.input_hashes:
                    node.input_hashes = dict(current_input_hashes_by_task[tid])
                    node.processing_state = TaskState.PENDING
            graph.add_task(node)

        # Cascade invalidation to any descendant whose upstream dependency is no longer COMPLETED
        for tid in graph.topological_order():
            node = graph._nodes[tid]
            if any(graph._nodes[dep].processing_state != TaskState.COMPLETED for dep in node.dependency_ids):
                node.processing_state = TaskState.PENDING
        return graph


def persist_snapshot_to_disk(snapshot: TaskGraphSnapshot, checkpoint_path: Path) -> None:
    checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
    checkpoint_path.write_text(
        json.dumps(snapshot.model_dump(mode="json"), indent=2, sort_keys=True),
        encoding="utf-8",
    )


def load_snapshot_from_disk(checkpoint_path: Path) -> TaskGraphSnapshot | None:
    if not checkpoint_path.exists():
        return None
    return TaskGraphSnapshot.model_validate_json(checkpoint_path.read_text(encoding="utf-8"))
