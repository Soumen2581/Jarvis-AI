"""Memory service — project and user-approved global scopes."""

from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import MemoryScope
from app.models.memory import MemoryEntry
from app.schemas.memory import MemoryCreate


async def list_memory(
    db: AsyncSession,
    *,
    project_id: UUID | None = None,
    scope: MemoryScope | None = None,
    include_global: bool = False,
) -> list[MemoryEntry]:
    stmt = select(MemoryEntry).order_by(MemoryEntry.created_at.desc())
    if scope is not None:
        stmt = stmt.where(MemoryEntry.scope == scope.value)
    elif project_id is not None and include_global:
        stmt = stmt.where(
            or_(
                MemoryEntry.project_id == project_id,
                MemoryEntry.scope == MemoryScope.GLOBAL.value,
            )
        )
    elif project_id is not None:
        stmt = stmt.where(MemoryEntry.project_id == project_id)
    result = await db.execute(stmt)
    return list(result.scalars().all())


async def create_memory(db: AsyncSession, payload: MemoryCreate) -> MemoryEntry:
    entry = MemoryEntry(
        project_id=payload.project_id if payload.scope == MemoryScope.PROJECT else None,
        scope=payload.scope.value,
        category=payload.category.value,
        title=payload.title,
        content=payload.content,
        extra_data=payload.extra_data or {},
    )
    db.add(entry)
    await db.flush()
    await db.refresh(entry)
    return entry
