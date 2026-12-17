"""Durable Redis+Postgres job queue.

PostgreSQL is authoritative. Redis only notifies workers of available job IDs.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.logging import get_logger
from app.db.redis import get_redis
from app.models.enums import WorkerJobStatus
from app.models.worker_job import WorkerJob

logger = get_logger("devos.queue")

JOB_RUN_AGENT_TASK = "run_agent_task"
JOB_SCHEDULE_READY = "schedule_ready_tasks"
JOB_PROACTIVE_TICK = "proactive_tick"
JOB_PROACTIVE_SCHEDULE_RUN = "proactive_schedule_run"


async def enqueue_job(
    db: AsyncSession,
    *,
    job_type: str,
    payload: dict[str, Any],
    idempotency_key: str,
    execution_session_id: UUID | None = None,
    task_id: UUID | None = None,
    max_attempts: int | None = None,
    delay_seconds: float = 0,
    settings: Settings | None = None,
) -> WorkerJob | None:
    """Create a job if idempotency key is new; push to Redis when pending."""
    settings = settings or get_settings()
    existing = await db.scalar(
        select(WorkerJob).where(WorkerJob.idempotency_key == idempotency_key)
    )
    if existing is not None:
        logger.info("job_duplicate_skipped", key=idempotency_key, job_id=str(existing.id))
        return None

    available_at = datetime.now(UTC) + timedelta(seconds=delay_seconds)
    job = WorkerJob(
        id=uuid4(),
        idempotency_key=idempotency_key,
        job_type=job_type,
        payload=payload,
        status=WorkerJobStatus.PENDING.value,
        execution_session_id=execution_session_id,
        task_id=task_id,
        max_attempts=max_attempts or settings.worker_max_attempts,
        available_at=available_at,
    )
    db.add(job)
    await db.flush()

    if delay_seconds <= 0:
        await _push_redis(job.id, settings)
    return job


async def _push_redis(job_id: UUID, settings: Settings) -> None:
    redis = get_redis()
    await redis.lpush(settings.redis_queue_key, str(job_id))


async def reclaim_stale_jobs(db: AsyncSession, *, older_than_seconds: int = 180) -> int:
    cutoff = datetime.now(UTC) - timedelta(seconds=older_than_seconds)
    result = await db.execute(
        update(WorkerJob)
        .where(
            WorkerJob.status.in_(
                [WorkerJobStatus.CLAIMED.value, WorkerJobStatus.RUNNING.value]
            ),
            WorkerJob.claimed_at.is_not(None),
            WorkerJob.claimed_at < cutoff,
        )
        .values(
            status=WorkerJobStatus.PENDING.value,
            claimed_at=None,
            claimed_by=None,
            available_at=datetime.now(UTC),
            last_error="Reclaimed after worker interruption",
        )
        .returning(WorkerJob.id)
    )
    ids = [row[0] for row in result.all()]
    settings = get_settings()
    for job_id in ids:
        await _push_redis(job_id, settings)
    return len(ids)


async def claim_next_job(db: AsyncSession, worker_id: str) -> WorkerJob | None:
    settings = get_settings()
    redis = get_redis()

    # Prefer Redis notification; fall back to Postgres poll for delayed/recovered jobs.
    job_id_raw = await redis.rpop(settings.redis_queue_key)
    job: WorkerJob | None = None
    if job_id_raw:
        try:
            job = await db.get(WorkerJob, UUID(str(job_id_raw)))
        except Exception:
            job = None

    if job is None:
        result = await db.execute(
            select(WorkerJob)
            .where(
                WorkerJob.status == WorkerJobStatus.PENDING.value,
                WorkerJob.available_at <= datetime.now(UTC),
            )
            .order_by(WorkerJob.available_at.asc())
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        job = result.scalar_one_or_none()
    else:
        # Lock the redis-notified row
        locked = await db.execute(
            select(WorkerJob)
            .where(WorkerJob.id == job.id)
            .with_for_update(skip_locked=True)
        )
        job = locked.scalar_one_or_none()

    if job is None:
        return None
    if job.status != WorkerJobStatus.PENDING.value:
        return None
    if await is_cancelled(job.execution_session_id):
        job.status = WorkerJobStatus.CANCELLED.value
        job.completed_at = datetime.now(UTC)
        await db.flush()
        return None

    job.status = WorkerJobStatus.CLAIMED.value
    job.claimed_at = datetime.now(UTC)
    job.claimed_by = worker_id
    job.attempts += 1
    await db.flush()
    return job


async def mark_running(db: AsyncSession, job: WorkerJob) -> None:
    job.status = WorkerJobStatus.RUNNING.value
    await db.flush()


async def mark_completed(db: AsyncSession, job: WorkerJob) -> None:
    job.status = WorkerJobStatus.COMPLETED.value
    job.completed_at = datetime.now(UTC)
    await db.flush()


async def mark_failed(
    db: AsyncSession,
    job: WorkerJob,
    error: str,
    *,
    retry: bool = True,
) -> None:
    settings = get_settings()
    job.last_error = error[:4000]
    if retry and job.attempts < job.max_attempts:
        delay = min(60.0, 2 ** max(job.attempts - 1, 0))
        job.status = WorkerJobStatus.PENDING.value
        job.claimed_at = None
        job.claimed_by = None
        job.available_at = datetime.now(UTC) + timedelta(seconds=delay)
        await db.flush()
        # Delayed: worker poll / reclaim will pick it up when available_at passes.
        # Also push a delayed reminder via Redis key expiry is optional; Postgres poll covers it.
        logger.info("job_retry_scheduled", job_id=str(job.id), delay=delay, attempt=job.attempts)
    else:
        job.status = WorkerJobStatus.DEAD.value if job.attempts >= job.max_attempts else WorkerJobStatus.FAILED.value
        job.completed_at = datetime.now(UTC)
        await db.flush()


async def request_cancel(session_id: UUID) -> None:
    settings = get_settings()
    redis = get_redis()
    await redis.set(f"{settings.redis_cancel_prefix}{session_id}", "1", ex=86400)


async def is_cancelled(session_id: UUID | None) -> bool:
    if session_id is None:
        return False
    settings = get_settings()
    redis = get_redis()
    return bool(await redis.exists(f"{settings.redis_cancel_prefix}{session_id}"))


async def clear_cancel(session_id: UUID) -> None:
    settings = get_settings()
    redis = get_redis()
    await redis.delete(f"{settings.redis_cancel_prefix}{session_id}")


async def push_delayed_ready(db: AsyncSession) -> int:
    """Push pending jobs whose available_at has passed (recovery / backoff)."""
    settings = get_settings()
    result = await db.execute(
        select(WorkerJob.id).where(
            WorkerJob.status == WorkerJobStatus.PENDING.value,
            WorkerJob.available_at <= datetime.now(UTC),
            or_(WorkerJob.claimed_by.is_(None), WorkerJob.claimed_by == ""),
        )
    )
    ids = [row[0] for row in result.all()]
    for job_id in ids:
        await _push_redis(job_id, settings)
    return len(ids)
