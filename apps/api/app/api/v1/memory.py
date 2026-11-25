"""Memory routes."""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.models.enums import MemoryScope
from app.schemas.memory import MemoryCreate, MemoryRead
from app.services import memory as memory_service
from app.services import projects as project_service
from app.services.event_bus import publish_system_event

router = APIRouter(prefix="/memory", tags=["memory"])


@router.get("", response_model=list[MemoryRead])
async def list_memory(
    project_id: UUID | None = Query(default=None),
    scope: MemoryScope | None = Query(default=None),
    include_global: bool = Query(default=False),
    db: AsyncSession = Depends(get_db),
) -> list[MemoryRead]:
    items = await memory_service.list_memory(
        db,
        project_id=project_id,
        scope=scope,
        include_global=include_global,
    )
    return [MemoryRead.model_validate(item) for item in items]


@router.post("", response_model=MemoryRead, status_code=status.HTTP_201_CREATED)
async def create_memory(
    payload: MemoryCreate,
    db: AsyncSession = Depends(get_db),
) -> MemoryRead:
    if payload.scope == MemoryScope.PROJECT:
        assert payload.project_id is not None
        project = await project_service.get_project(db, payload.project_id)
        if project is None:
            raise HTTPException(status_code=404, detail="Project not found")
    entry = await memory_service.create_memory(db, payload)
    if payload.scope == MemoryScope.GLOBAL:
        await publish_system_event(
            db,
            subsystem="memory",
            event_type="memory.global_written",
            message=f"Global memory saved: {payload.title}",
            payload={"memory_id": str(entry.id), "title": payload.title},
        )
    return MemoryRead.model_validate(entry)
