"""File lease coordination backed by PostgreSQL."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models.enums import FileLeaseMode
from app.models.file_lease import FileLease


class LeaseConflictError(Exception):
    def __init__(self, path: str, holder: str):
        self.path = path
        self.holder = holder
        super().__init__(f"Write lease conflict on '{path}' held by '{holder}'")


def _active_filter(now: datetime):
    return and_(FileLease.released_at.is_(None), FileLease.expires_at > now)


async def acquire_leases(
    db: AsyncSession,
    *,
    session_id: UUID,
    task_id: UUID,
    agent_run_id: UUID,
    holder_agent: str,
    read_paths: list[str],
    write_paths: list[str],
) -> list[FileLease]:
    settings = get_settings()
    now = datetime.now(UTC)
    expires = now + timedelta(seconds=settings.file_lease_ttl_seconds)
    acquired: list[FileLease] = []

    # Normalize & de-dupe
    write_set = {p.strip() for p in write_paths if p and p.strip()}
    read_set = {p.strip() for p in read_paths if p and p.strip()} - write_set

    for path in sorted(write_set):
        conflict = await db.scalar(
            select(FileLease).where(
                FileLease.execution_session_id == session_id,
                FileLease.path == path,
                FileLease.mode == FileLeaseMode.WRITE.value,
                _active_filter(now),
            )
        )
        if conflict is not None:
            raise LeaseConflictError(path, conflict.holder_agent)
        lease = FileLease(
            execution_session_id=session_id,
            task_id=task_id,
            agent_run_id=agent_run_id,
            path=path,
            mode=FileLeaseMode.WRITE.value,
            holder_agent=holder_agent,
            expires_at=expires,
        )
        db.add(lease)
        acquired.append(lease)

    for path in sorted(read_set):
        # Reads are allowed alongside other reads; blocked only by foreign write leases.
        conflict = await db.scalar(
            select(FileLease).where(
                FileLease.execution_session_id == session_id,
                FileLease.path == path,
                FileLease.mode == FileLeaseMode.WRITE.value,
                _active_filter(now),
                FileLease.holder_agent != holder_agent,
            )
        )
        if conflict is not None:
            raise LeaseConflictError(path, conflict.holder_agent)
        lease = FileLease(
            execution_session_id=session_id,
            task_id=task_id,
            agent_run_id=agent_run_id,
            path=path,
            mode=FileLeaseMode.READ.value,
            holder_agent=holder_agent,
            expires_at=expires,
        )
        db.add(lease)
        acquired.append(lease)

    await db.flush()
    return acquired


async def renew_leases(
    db: AsyncSession,
    *,
    agent_run_id: UUID,
    ttl_seconds: int | None = None,
) -> int:
    settings = get_settings()
    now = datetime.now(UTC)
    expires = now + timedelta(seconds=ttl_seconds or settings.file_lease_ttl_seconds)
    result = await db.execute(
        select(FileLease).where(
            FileLease.agent_run_id == agent_run_id,
            FileLease.released_at.is_(None),
        )
    )
    leases = list(result.scalars().all())
    for lease in leases:
        lease.expires_at = expires
    await db.flush()
    return len(leases)


async def release_leases(db: AsyncSession, *, agent_run_id: UUID) -> int:
    now = datetime.now(UTC)
    result = await db.execute(
        select(FileLease).where(
            FileLease.agent_run_id == agent_run_id,
            FileLease.released_at.is_(None),
        )
    )
    leases = list(result.scalars().all())
    for lease in leases:
        lease.released_at = now
    await db.flush()
    return len(leases)


async def expire_stale_leases(db: AsyncSession) -> int:
    now = datetime.now(UTC)
    result = await db.execute(
        select(FileLease).where(
            FileLease.released_at.is_(None),
            FileLease.expires_at <= now,
        )
    )
    leases = list(result.scalars().all())
    for lease in leases:
        lease.released_at = now
    await db.flush()
    return len(leases)
