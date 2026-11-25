"""Persisted execution event log (SSE resume source)."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.agent_event import AgentEvent
from app.models.enums import AgentEventType


async def next_sequence(db: AsyncSession, session_id: UUID) -> int:
    current = await db.scalar(
        select(func.coalesce(func.max(AgentEvent.sequence), 0)).where(
            AgentEvent.execution_session_id == session_id
        )
    )
    return int(current or 0) + 1


async def emit_event(
    db: AsyncSession,
    *,
    session_id: UUID,
    event_type: AgentEventType | str,
    message: str,
    task_id: UUID | None = None,
    agent_run_id: UUID | None = None,
    payload: dict[str, Any] | None = None,
) -> AgentEvent:
    seq = await next_sequence(db, session_id)
    event = AgentEvent(
        execution_session_id=session_id,
        sequence=seq,
        event_type=event_type.value if isinstance(event_type, AgentEventType) else str(event_type),
        message=message,
        task_id=task_id,
        agent_run_id=agent_run_id,
        payload=payload or {},
    )
    db.add(event)
    await db.flush()
    return event


async def list_events(
    db: AsyncSession,
    session_id: UUID,
    *,
    after_sequence: int = 0,
    limit: int = 500,
) -> list[AgentEvent]:
    result = await db.execute(
        select(AgentEvent)
        .where(
            AgentEvent.execution_session_id == session_id,
            AgentEvent.sequence > after_sequence,
        )
        .order_by(AgentEvent.sequence.asc())
        .limit(limit)
    )
    return list(result.scalars().all())
