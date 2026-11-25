"""Task routes."""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.models.enums import TaskStatus
from app.schemas.task import TaskCreate, TaskRead, TaskUpdate
from app.services import projects as project_service
from app.services import tasks as task_service
from app.services.agents import get_agent

router = APIRouter(prefix="/tasks", tags=["tasks"])


@router.get("", response_model=list[TaskRead])
async def list_tasks(
    project_id: UUID | None = Query(default=None),
    status_filter: TaskStatus | None = Query(default=None, alias="status"),
    db: AsyncSession = Depends(get_db),
) -> list[TaskRead]:
    items = await task_service.list_tasks(db, project_id=project_id, status=status_filter)
    return [TaskRead.model_validate(item) for item in items]


@router.post("", response_model=TaskRead, status_code=status.HTTP_201_CREATED)
async def create_task(
    payload: TaskCreate,
    db: AsyncSession = Depends(get_db),
) -> TaskRead:
    project = await project_service.get_project(db, payload.project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    if payload.assigned_agent and get_agent(payload.assigned_agent) is None:
        raise HTTPException(status_code=400, detail=f"Unknown agent: {payload.assigned_agent}")
    task = await task_service.create_task(db, payload)
    return TaskRead.model_validate(task)


@router.get("/{task_id}", response_model=TaskRead)
async def get_task(task_id: UUID, db: AsyncSession = Depends(get_db)) -> TaskRead:
    task = await task_service.get_task(db, task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    return TaskRead.model_validate(task)


@router.patch("/{task_id}", response_model=TaskRead)
async def update_task(
    task_id: UUID,
    payload: TaskUpdate,
    db: AsyncSession = Depends(get_db),
) -> TaskRead:
    task = await task_service.get_task(db, task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    if payload.assigned_agent and get_agent(payload.assigned_agent) is None:
        raise HTTPException(status_code=400, detail=f"Unknown agent: {payload.assigned_agent}")
    updated = await task_service.update_task(db, task, payload)
    return TaskRead.model_validate(updated)
