"""DevOS worker process — claims Redis-notified jobs and executes agents."""

from __future__ import annotations

import asyncio
import signal
import socket
import uuid
from contextlib import suppress
from uuid import UUID

from app.core.config import get_settings
from app.core.logging import configure_logging, get_logger
from app.db.redis import close_redis, get_redis
from app.db.session import AsyncSessionLocal
from app.models.task import Task
from app.models.worker_job import WorkerJob
from app.services import queue as queue_service
from app.services.agent_runtime import AgentRuntime, AgentRuntimeError
from app.services.leases import expire_stale_leases
from app.services.orchestrator import Orchestrator

logger = get_logger("devos.worker")


class Worker:
    def __init__(self) -> None:
        self.settings = get_settings()
        self.worker_id = (
            self.settings.worker_id
            or f"{socket.gethostname()}:{uuid.uuid4().hex[:8]}"
        )
        self._stop = asyncio.Event()
        self.runtime = AgentRuntime()
        self.orchestrator = Orchestrator()
        self._sem = asyncio.Semaphore(self.settings.worker_concurrency)

    def request_stop(self) -> None:
        logger.info("worker_shutdown_requested", worker_id=self.worker_id)
        self._stop.set()

    async def run(self) -> None:
        logger.info("worker_starting", worker_id=self.worker_id)
        redis = get_redis()
        await redis.set(
            f"devos:worker:{self.worker_id}",
            "alive",
            ex=self.settings.worker_heartbeat_seconds * 3,
        )

        async with AsyncSessionLocal() as db:
            reclaimed = await queue_service.reclaim_stale_jobs(
                db, older_than_seconds=self.settings.worker_job_timeout_seconds
            )
            await db.commit()
            if reclaimed:
                logger.info("reclaimed_stale_jobs", count=reclaimed)

        heartbeat = asyncio.create_task(self._heartbeat_loop())
        poller = asyncio.create_task(self._poll_loop())
        try:
            await self._stop.wait()
        finally:
            heartbeat.cancel()
            poller.cancel()
            with suppress(asyncio.CancelledError):
                await heartbeat
            with suppress(asyncio.CancelledError):
                await poller
            await close_redis()
            logger.info("worker_stopped", worker_id=self.worker_id)

    async def _heartbeat_loop(self) -> None:
        redis = get_redis()
        while not self._stop.is_set():
            await redis.set(
                f"devos:worker:{self.worker_id}",
                "alive",
                ex=self.settings.worker_heartbeat_seconds * 3,
            )
            async with AsyncSessionLocal() as db:
                await expire_stale_leases(db)
                await queue_service.push_delayed_ready(db)
                if self.settings.proactive_enabled:
                    from app.services.proactive.engine import enqueue_proactive_tick

                    await enqueue_proactive_tick(db)
                await db.commit()
            await asyncio.sleep(self.settings.worker_heartbeat_seconds)

    async def _poll_loop(self) -> None:
        while not self._stop.is_set():
            claimed = False
            job_id: UUID | None = None
            async with self._sem:
                async with AsyncSessionLocal() as db:
                    job = await queue_service.claim_next_job(db, self.worker_id)
                    if job is not None:
                        claimed = True
                        job_id = job.id
                    await db.commit()
                if claimed and job_id is not None:
                    await self._process_job(job_id)
            if not claimed:
                await asyncio.sleep(self.settings.worker_poll_interval_seconds)

    async def _process_job(self, job_id: UUID) -> None:
        async with AsyncSessionLocal() as db:
            job = await db.get(WorkerJob, job_id)
            if job is None:
                return
            try:
                await queue_service.mark_running(db, job)
                await db.commit()

                if job.job_type == queue_service.JOB_RUN_AGENT_TASK:
                    task_id = UUID(str(job.payload["task_id"]))
                    session_id = UUID(str(job.payload["execution_session_id"]))
                    if await queue_service.is_cancelled(session_id):
                        job = await db.get(WorkerJob, job_id)
                        if job:
                            await queue_service.mark_completed(db, job)
                            await db.commit()
                        return

                    task = await db.get(Task, task_id)
                    if task is None:
                        raise AgentRuntimeError("Task not found")

                    try:
                        await asyncio.wait_for(
                            self.runtime.execute_task(
                                db,
                                task=task,
                                session_id=session_id,
                                worker_id=self.worker_id,
                            ),
                            timeout=self.settings.worker_job_timeout_seconds,
                        )
                        job = await db.get(WorkerJob, job_id)
                        if job:
                            await queue_service.mark_completed(db, job)
                        await self.orchestrator.schedule_ready_tasks(db, session_id)
                        await db.commit()
                    except Exception as exc:  # noqa: BLE001
                        await db.rollback()
                        async with AsyncSessionLocal() as db2:
                            job2 = await db2.get(WorkerJob, job_id)
                            task2 = await db2.get(Task, task_id)
                            if job2:
                                should_retry = bool(
                                    task2
                                    and task2.retry_count <= task2.max_retries
                                    and "No AI provider" not in str(exc)
                                )
                                await queue_service.mark_failed(
                                    db2, job2, str(exc), retry=should_retry
                                )
                                if should_retry and task2:
                                    await queue_service.enqueue_job(
                                        db2,
                                        job_type=queue_service.JOB_RUN_AGENT_TASK,
                                        payload={
                                            "execution_session_id": str(session_id),
                                            "task_id": str(task_id),
                                        },
                                        idempotency_key=(
                                            f"run:{session_id}:{task_id}:attempt:{task2.retry_count}"
                                        ),
                                        execution_session_id=session_id,
                                        task_id=task_id,
                                        delay_seconds=min(
                                            60, 2 ** max(task2.retry_count - 1, 0)
                                        ),
                                    )
                                await self.orchestrator.schedule_ready_tasks(db2, session_id)
                                await db2.commit()
                        logger.exception("job_failed", job_id=str(job_id))

                elif job.job_type == queue_service.JOB_SCHEDULE_READY:
                    session_id = UUID(str(job.payload["execution_session_id"]))
                    await self.orchestrator.schedule_ready_tasks(db, session_id)
                    job = await db.get(WorkerJob, job_id)
                    if job:
                        await queue_service.mark_completed(db, job)
                    await db.commit()
                elif job.job_type == queue_service.JOB_PROACTIVE_TICK:
                    from app.services.proactive.engine import get_proactive_engine

                    engine = get_proactive_engine(db)
                    await engine.tick(worker_id=self.worker_id)
                    job = await db.get(WorkerJob, job_id)
                    if job:
                        await queue_service.mark_completed(db, job)
                    await db.commit()
                elif job.job_type == queue_service.JOB_PROACTIVE_SCHEDULE_RUN:
                    from app.services.proactive.engine import get_proactive_engine

                    engine = get_proactive_engine(db)
                    await engine.run_schedule(
                        schedule_id=UUID(str(job.payload["schedule_id"])),
                        run_id=UUID(str(job.payload["run_id"])),
                        worker_id=self.worker_id,
                    )
                    job = await db.get(WorkerJob, job_id)
                    if job:
                        await queue_service.mark_completed(db, job)
                    await db.commit()
                else:
                    job = await db.get(WorkerJob, job_id)
                    if job:
                        await queue_service.mark_failed(
                            db, job, f"Unknown job type {job.job_type}", retry=False
                        )
                        await db.commit()
            except Exception as exc:  # noqa: BLE001
                logger.exception("job_process_error", job_id=str(job_id))
                with suppress(Exception):
                    await db.rollback()
                async with AsyncSessionLocal() as db3:
                    job3 = await db3.get(WorkerJob, job_id)
                    if job3:
                        await queue_service.mark_failed(db3, job3, str(exc), retry=True)
                        await db3.commit()


async def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    worker = Worker()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        with suppress(NotImplementedError):
            loop.add_signal_handler(sig, worker.request_stop)
    await worker.run()


if __name__ == "__main__":
    asyncio.run(main())
