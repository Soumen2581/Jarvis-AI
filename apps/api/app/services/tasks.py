"""Task service."""

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import TaskStatus
from app.models.task import Task
from app.schemas.task import TaskCreate, TaskUpdate


async def list_tasks(
    db: AsyncSession,
    *,
    project_id: UUID | None = None,
    status: TaskStatus | None = None,
) -> list[Task]:
    stmt = select(Task).order_by(Task.created_at.desc())
    if project_id is not None:
        stmt = stmt.where(Task.project_id == project_id)
    if status is not None:
        stmt = stmt.where(Task.status == status.value)
    result = await db.execute(stmt)
    return list(result.scalars().all())


async def get_task(db: AsyncSession, task_id: UUID) -> Task | None:
    return await db.get(Task, task_id)


async def create_task(db: AsyncSession, payload: TaskCreate) -> Task:
    task = Task(
        project_id=payload.project_id,
        title=payload.title,
        description=payload.description,
        priority=payload.priority.value,
        assigned_agent=payload.assigned_agent,
        parent_task_id=payload.parent_task_id,
        extra_data=payload.extra_data or {},
        status=TaskStatus.PENDING.value,
    )
    db.add(task)
    await db.flush()
    await db.refresh(task)
    return task


async def update_task(db: AsyncSession, task: Task, payload: TaskUpdate) -> Task:
    data = payload.model_dump(exclude_unset=True)
    now = datetime.now(UTC)

    if "status" in data and data["status"] is not None:
        new_status = data["status"]
        status_value = new_status.value if hasattr(new_status, "value") else str(new_status)
        if status_value == TaskStatus.RUNNING.value and task.started_at is None:
            task.started_at = now
        if status_value in {
            TaskStatus.COMPLETED.value,
            TaskStatus.FAILED.value,
            TaskStatus.CANCELLED.value,
        }:
            task.completed_at = now
        data["status"] = status_value

    for key, value in data.items():
        if hasattr(value, "value"):
            value = value.value
        setattr(task, key, value)

    await db.flush()
    await db.refresh(task)
    return task
