"""Event-driven communication helper across subsystems.

Execution-scoped events continue to use agent_events (SSE).
Cross-subsystem audit uses system_events.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import AgentEventType
from app.models.system_event import SystemEvent
from app.services import events as execution_events


async def _next_system_sequence(db: AsyncSession, subsystem: str) -> int:
    current = await db.scalar(
        select(func.coalesce(func.max(SystemEvent.sequence), 0)).where(
            SystemEvent.subsystem == subsystem
        )
    )
    return int(current or 0) + 1


async def publish_system_event(
    db: AsyncSession,
    *,
    subsystem: str,
    event_type: str,
    message: str,
    project_id: UUID | None = None,
    execution_session_id: UUID | None = None,
    payload: dict[str, Any] | None = None,
) -> SystemEvent:
    event = SystemEvent(
        sequence=await _next_system_sequence(db, subsystem),
        subsystem=subsystem,
        event_type=event_type,
        message=message,
        project_id=project_id,
        execution_session_id=execution_session_id,
        payload=payload or {},
    )
    db.add(event)
    await db.flush()
    return event


async def publish_execution_event(
    db: AsyncSession,
    *,
    session_id: UUID,
    event_type: AgentEventType | str,
    message: str,
    task_id: UUID | None = None,
    agent_run_id: UUID | None = None,
    payload: dict[str, Any] | None = None,
):
    """Compatibility wrapper around the Phase 2 execution event log."""
    return await execution_events.emit_event(
        db,
        session_id=session_id,
        event_type=event_type,
        message=message,
        task_id=task_id,
        agent_run_id=agent_run_id,
        payload=payload,
    )


async def list_system_events(
    db: AsyncSession,
    *,
    subsystem: str | None = None,
    project_id: UUID | None = None,
    after_sequence: int = 0,
    limit: int = 200,
) -> list[SystemEvent]:
    stmt = select(SystemEvent).where(SystemEvent.sequence > after_sequence)
    if subsystem:
        stmt = stmt.where(SystemEvent.subsystem == subsystem)
    if project_id is not None:
        stmt = stmt.where(SystemEvent.project_id == project_id)
    stmt = stmt.order_by(SystemEvent.created_at.asc(), SystemEvent.sequence.asc()).limit(limit)
    result = await db.execute(stmt)
    return list(result.scalars().all())
