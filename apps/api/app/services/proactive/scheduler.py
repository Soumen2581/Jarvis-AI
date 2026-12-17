"""Persistent proactive scheduler — Postgres source of truth, multi-worker safe."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.proactive import ProactiveSchedule, ProactiveScheduleRun
from app.services.event_bus import publish_system_event
from app.services.queue import enqueue_job

JOB_PROACTIVE_SCHEDULE_RUN = "proactive_schedule_run"
LOCK_STALE_SECONDS = 300


def _tz(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name or "UTC")
    except ZoneInfoNotFoundError:
        return ZoneInfo("UTC")


def now_utc() -> datetime:
    return datetime.now(UTC)


def compute_next_run(schedule: ProactiveSchedule, *, after: datetime | None = None) -> datetime | None:
    """Compute next fire time in UTC from schedule definition."""
    after = after or now_utc()
    if after.tzinfo is None:
        after = after.replace(tzinfo=UTC)

    if schedule.kind == "once":
        if schedule.run_at is None:
            return None
        run_at = schedule.run_at if schedule.run_at.tzinfo else schedule.run_at.replace(tzinfo=UTC)
        return run_at if run_at > after else None

    if schedule.kind == "interval":
        seconds = int(schedule.interval_seconds or 0)
        if seconds <= 0:
            return None
        base = schedule.last_run_at or after
        if base.tzinfo is None:
            base = base.replace(tzinfo=UTC)
        nxt = base + timedelta(seconds=seconds)
        # Missed recovery: catch up one step at a time from last_run, but never schedule in the past
        while nxt <= after:
            nxt = nxt + timedelta(seconds=seconds)
        return nxt

    if schedule.kind == "cron":
        # Minimal daily HH:MM support via cron_expr "m h * * *" or "daily:HH:MM"
        tz = _tz(schedule.timezone)
        local_after = after.astimezone(tz)
        hour, minute = 9, 0
        expr = (schedule.cron_expr or "").strip()
        if expr.startswith("daily:"):
            parts = expr.split(":", 2)
            if len(parts) >= 3:
                hour, minute = int(parts[1]), int(parts[2])
        else:
            bits = expr.split()
            if len(bits) >= 2 and bits[0].isdigit() and bits[1].isdigit():
                minute, hour = int(bits[0]), int(bits[1])
        candidate = local_after.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if candidate <= local_after:
            candidate = candidate + timedelta(days=1)
        return candidate.astimezone(UTC)

    # conditional — next evaluation deferred to monitor tick
    return after + timedelta(minutes=15)


async def create_schedule(
    db: AsyncSession,
    *,
    name: str,
    kind: str,
    workflow_type: str,
    project_id: UUID | None = None,
    user_id: UUID | None = None,
    interval_seconds: int | None = None,
    cron_expr: str | None = None,
    run_at: datetime | None = None,
    timezone: str = "UTC",
    payload: dict[str, Any] | None = None,
    requires_approval: bool = True,
    enabled: bool = True,
) -> ProactiveSchedule:
    row = ProactiveSchedule(
        name=name,
        kind=kind,
        workflow_type=workflow_type,
        project_id=project_id,
        user_id=user_id,
        interval_seconds=interval_seconds,
        cron_expr=cron_expr,
        run_at=run_at,
        timezone=timezone,
        payload=payload or {},
        requires_approval=requires_approval,
        enabled=enabled,
    )
    row.next_run_at = compute_next_run(row, after=now_utc() - timedelta(seconds=1))
    db.add(row)
    await db.flush()
    await publish_system_event(
        db,
        subsystem="proactive.scheduler",
        event_type="schedule.created",
        message=f"Schedule created: {name}",
        project_id=project_id,
        payload={"schedule_id": str(row.id), "kind": kind},
    )
    return row


async def claim_due_schedules(
    db: AsyncSession,
    *,
    worker_id: str,
    limit: int = 10,
) -> list[ProactiveSchedule]:
    """Claim due schedules with row locks — prevents duplicate multi-worker execution."""
    now = now_utc()
    stale = now - timedelta(seconds=LOCK_STALE_SECONDS)
    stmt = (
        select(ProactiveSchedule)
        .where(
            ProactiveSchedule.enabled.is_(True),
            ProactiveSchedule.paused.is_(False),
            ProactiveSchedule.cancelled_at.is_(None),
            ProactiveSchedule.next_run_at.is_not(None),
            ProactiveSchedule.next_run_at <= now,
            or_(
                ProactiveSchedule.locked_at.is_(None),
                ProactiveSchedule.locked_at < stale,
            ),
        )
        .order_by(ProactiveSchedule.next_run_at.asc())
        .limit(limit)
        .with_for_update(skip_locked=True)
    )
    result = await db.execute(stmt)
    rows = list(result.scalars().all())
    for row in rows:
        row.locked_by = worker_id
        row.locked_at = now
    await db.flush()
    return rows


async def enqueue_claimed_runs(
    db: AsyncSession,
    schedules: list[ProactiveSchedule],
    *,
    worker_id: str,
) -> list[ProactiveScheduleRun]:
    runs: list[ProactiveScheduleRun] = []
    for schedule in schedules:
        scheduled_for = schedule.next_run_at or now_utc()
        run = ProactiveScheduleRun(
            schedule_id=schedule.id,
            status="queued",
            worker_id=worker_id,
            scheduled_for=scheduled_for,
        )
        db.add(run)
        await db.flush()
        # Idempotent per schedule fire time
        key = f"proactive:sched:{schedule.id}:{scheduled_for.isoformat()}"
        await enqueue_job(
            db,
            job_type=JOB_PROACTIVE_SCHEDULE_RUN,
            payload={
                "schedule_id": str(schedule.id),
                "run_id": str(run.id),
            },
            idempotency_key=key,
            max_attempts=schedule.max_retries,
        )
        runs.append(run)
    await db.flush()
    return runs


async def complete_schedule_run(
    db: AsyncSession,
    *,
    schedule: ProactiveSchedule,
    run: ProactiveScheduleRun,
    result: dict[str, Any],
    error: str | None = None,
) -> None:
    now = now_utc()
    run.finished_at = now
    run.started_at = run.started_at or now
    run.result = result
    if error:
        run.error = error
        run.status = "failed"
        if run.attempt >= schedule.max_retries:
            run.dead_letter = True
            run.status = "dead"
    else:
        run.status = "completed"

    schedule.last_run_at = now
    schedule.locked_by = None
    schedule.locked_at = None
    if schedule.kind == "once":
        schedule.enabled = False
        schedule.next_run_at = None
    else:
        schedule.next_run_at = compute_next_run(schedule, after=now)
    await db.flush()


async def pause_schedule(db: AsyncSession, schedule_id: UUID) -> ProactiveSchedule | None:
    row = await db.get(ProactiveSchedule, schedule_id)
    if row is None or row.cancelled_at is not None:
        return None
    row.paused = True
    row.locked_by = None
    row.locked_at = None
    await db.flush()
    return row


async def resume_schedule(db: AsyncSession, schedule_id: UUID) -> ProactiveSchedule | None:
    row = await db.get(ProactiveSchedule, schedule_id)
    if row is None or row.cancelled_at is not None:
        return None
    row.paused = False
    if row.next_run_at is None:
        row.next_run_at = compute_next_run(row, after=now_utc())
    await db.flush()
    return row


async def cancel_schedule(db: AsyncSession, schedule_id: UUID) -> ProactiveSchedule | None:
    row = await db.get(ProactiveSchedule, schedule_id)
    if row is None:
        return None
    row.cancelled_at = now_utc()
    row.enabled = False
    row.paused = True
    row.locked_by = None
    row.locked_at = None
    await db.flush()
    return row
