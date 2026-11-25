"""DAG validation, topological ordering, and ready-task detection."""

from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import TaskStatus
from app.models.task import Task
from app.models.task_dependency import TaskDependency
from app.schemas.execution import ExecutionPlan, PlanTaskSpec


class DAGValidationError(ValueError):
    pass


@dataclass
class DAGSnapshot:
    tasks: list[Task]
    dependencies: list[TaskDependency]
    adjacency: dict[UUID, set[UUID]]  # task -> set of tasks it depends on
    reverse: dict[UUID, set[UUID]]  # dependency -> dependents


def validate_plan_dag(plan: ExecutionPlan) -> list[str]:
    """Return topological order of plan task keys. Raises on cycles / invalid edges."""
    graph: dict[str, set[str]] = {t.key: set(t.depends_on) for t in plan.tasks}
    indegree = {k: 0 for k in graph}
    dependents: dict[str, set[str]] = defaultdict(set)
    for key, deps in graph.items():
        for dep in deps:
            if dep not in graph:
                raise DAGValidationError(f"Unknown dependency '{dep}' for '{key}'")
            if dep == key:
                raise DAGValidationError(f"Self-dependency on '{key}'")
            dependents[dep].add(key)
            indegree[key] += 1

    queue = deque([k for k, d in indegree.items() if d == 0])
    order: list[str] = []
    while queue:
        node = queue.popleft()
        order.append(node)
        for child in dependents[node]:
            indegree[child] -= 1
            if indegree[child] == 0:
                queue.append(child)

    if len(order) != len(graph):
        raise DAGValidationError("Circular dependency detected in plan DAG")
    return order


def validate_agent_assignments(plan: ExecutionPlan, known_agents: set[str]) -> None:
    for task in plan.tasks:
        if task.agent not in known_agents:
            raise DAGValidationError(f"Unknown agent '{task.agent}' for task '{task.key}'")


async def load_session_dag(db: AsyncSession, session_id: UUID) -> DAGSnapshot:
    tasks = list(
        (
            await db.execute(
                select(Task)
                .where(Task.execution_session_id == session_id)
                .order_by(Task.created_at.asc())
            )
        )
        .scalars()
        .all()
    )
    deps = list(
        (
            await db.execute(
                select(TaskDependency).where(TaskDependency.execution_session_id == session_id)
            )
        )
        .scalars()
        .all()
    )
    adjacency: dict[UUID, set[UUID]] = {t.id: set() for t in tasks}
    reverse: dict[UUID, set[UUID]] = {t.id: set() for t in tasks}
    for edge in deps:
        adjacency[edge.task_id].add(edge.depends_on_task_id)
        reverse[edge.depends_on_task_id].add(edge.task_id)
    return DAGSnapshot(tasks=tasks, dependencies=deps, adjacency=adjacency, reverse=reverse)


def topological_order(snapshot: DAGSnapshot) -> list[UUID]:
    indegree = {t.id: len(snapshot.adjacency[t.id]) for t in snapshot.tasks}
    queue = deque([tid for tid, deg in indegree.items() if deg == 0])
    order: list[UUID] = []
    while queue:
        node = queue.popleft()
        order.append(node)
        for child in snapshot.reverse[node]:
            indegree[child] -= 1
            if indegree[child] == 0:
                queue.append(child)
    if len(order) != len(snapshot.tasks):
        raise DAGValidationError("Persisted DAG contains a cycle")
    return order


def ready_tasks(snapshot: DAGSnapshot) -> list[Task]:
    """Tasks whose dependencies are all completed and that are pending/queued."""
    status_by_id = {t.id: t.status for t in snapshot.tasks}
    ready: list[Task] = []
    for task in snapshot.tasks:
        if task.status not in {TaskStatus.PENDING.value, TaskStatus.QUEUED.value}:
            continue
        deps = snapshot.adjacency.get(task.id, set())
        if all(status_by_id.get(dep) == TaskStatus.COMPLETED.value for dep in deps):
            ready.append(task)
    return ready


def blocked_by_failed_deps(snapshot: DAGSnapshot) -> list[Task]:
    status_by_id = {t.id: t.status for t in snapshot.tasks}
    blocked: list[Task] = []
    for task in snapshot.tasks:
        if task.status in {
            TaskStatus.COMPLETED.value,
            TaskStatus.FAILED.value,
            TaskStatus.CANCELLED.value,
        }:
            continue
        deps = snapshot.adjacency.get(task.id, set())
        if any(status_by_id.get(dep) == TaskStatus.FAILED.value for dep in deps):
            blocked.append(task)
    return blocked


def plan_tasks_by_key(plan: ExecutionPlan) -> dict[str, PlanTaskSpec]:
    return {t.key: t for t in plan.tasks}
