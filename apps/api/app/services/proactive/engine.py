"""ProactiveEngine — evaluates schedules/events; reuses orchestration & approvals.

Does not create a parallel agent/DAG engine.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.interfaces.proactive import (
    ProactiveAlert,
    ProactiveIntelligenceEngine,
    ScheduledWorkflow,
)
from app.models.proactive import (
    ProactiveRecommendationRow,
    ProactiveSchedule,
    ProactiveScheduleRun,
)
from app.services.event_bus import publish_system_event
from app.services.notifications import create_notification
from app.services.proactive import monitor as monitor_service
from app.services.proactive import scheduler as scheduler_service
from app.services.proactive.autonomy import can_auto_execute, get_or_create_settings
from app.services.proactive.decision import build_health_recommendation
from app.services.queue import enqueue_job

JOB_PROACTIVE_TICK = "proactive_tick"


class ProactiveEngine(ProactiveIntelligenceEngine):
    def __init__(self, db: AsyncSession, settings: Settings | None = None) -> None:
        self.db = db
        self.settings = settings or get_settings()

    async def list_workflows(self) -> list[ScheduledWorkflow]:
        result = await self.db.execute(
            select(ProactiveSchedule)
            .where(ProactiveSchedule.cancelled_at.is_(None))
            .order_by(ProactiveSchedule.created_at.desc())
            .limit(100)
        )
        rows = result.scalars().all()
        return [
            ScheduledWorkflow(
                id=str(r.id),
                name=r.name,
                cron=r.cron_expr,
                interval_seconds=r.interval_seconds,
                enabled=r.enabled and not r.paused,
                project_id=r.project_id,
                requires_approval=r.requires_approval,
                payload={"workflow_type": r.workflow_type, **(r.payload or {})},
            )
            for r in rows
        ]

    async def evaluate(self) -> list[ProactiveAlert]:
        result = await self.db.execute(
            select(ProactiveRecommendationRow)
            .where(ProactiveRecommendationRow.status == "open")
            .order_by(ProactiveRecommendationRow.created_at.desc())
            .limit(20)
        )
        alerts: list[ProactiveAlert] = []
        for row in result.scalars().all():
            alerts.append(
                ProactiveAlert(
                    title=row.title,
                    body=row.summary[:500],
                    severity=row.priority,
                    created_at=row.created_at,
                    project_id=row.project_id,
                    source_event_id=str(row.source_event_id) if row.source_event_id else None,
                )
            )
        return alerts

    async def tick(self, *, worker_id: str = "api") -> dict[str, Any]:
        if not self.settings.proactive_enabled:
            return {
                "ok": True,
                "executed": False,
                "message": "Proactive engine disabled by configuration",
            }

        monitor_result = await monitor_service.run_monitor_pass(self.db)
        due = await scheduler_service.claim_due_schedules(self.db, worker_id=worker_id)
        runs = await scheduler_service.enqueue_claimed_runs(self.db, due, worker_id=worker_id)

        await publish_system_event(
            self.db,
            subsystem="proactive",
            event_type="proactive.tick",
            message="Proactive tick completed",
            payload={
                "due_schedules": len(due),
                "enqueued_runs": len(runs),
                "monitor": monitor_result,
            },
        )
        return {
            "ok": True,
            "executed": True,
            "due_schedules": len(due),
            "enqueued_runs": len(runs),
            "monitor": monitor_result,
        }

    async def run_schedule(
        self,
        *,
        schedule_id: UUID,
        run_id: UUID,
        worker_id: str,
    ) -> dict[str, Any]:
        schedule = await self.db.get(ProactiveSchedule, schedule_id)
        run = await self.db.get(ProactiveScheduleRun, run_id)
        if schedule is None or run is None:
            return {"ok": False, "error": "schedule_or_run_missing"}
        if schedule.cancelled_at is not None or schedule.paused:
            run.status = "cancelled"
            run.finished_at = datetime.now(UTC)
            await self.db.flush()
            return {"ok": False, "error": "schedule_paused_or_cancelled"}

        run.status = "running"
        run.started_at = datetime.now(UTC)
        run.worker_id = worker_id
        await self.db.flush()

        try:
            result = await self._execute_workflow(schedule)
            await scheduler_service.complete_schedule_run(
                self.db, schedule=schedule, run=run, result=result
            )
            return {"ok": True, "result": result}
        except Exception as exc:  # noqa: BLE001
            await scheduler_service.complete_schedule_run(
                self.db,
                schedule=schedule,
                run=run,
                result={},
                error=str(exc),
            )
            return {"ok": False, "error": str(exc)}

    async def _execute_workflow(self, schedule: ProactiveSchedule) -> dict[str, Any]:
        """Run known workflow types inside permission boundaries — no unrestricted shell."""
        settings = await get_or_create_settings(
            self.db, user_id=schedule.user_id, project_id=schedule.project_id
        )
        wtype = schedule.workflow_type

        if wtype in {"health_report", "daily_health", "project_health"}:
            if schedule.project_id is None:
                return {"message": "health_report requires project_id", "executed": False}
            # Always produce recommendation at LEVEL >= 1; never auto-approve execution
            signals = [
                f"workflow={wtype}",
                f"schedule={schedule.name}",
                f"autonomy={settings.autonomy_level}",
            ]
            # Gather light internal stats
            from app.models.execution import ExecutionSession
            from app.models.task import Task

            failed_execs = (
                await self.db.execute(
                    select(ExecutionSession).where(
                        ExecutionSession.project_id == schedule.project_id,
                        ExecutionSession.status == "failed",
                    ).limit(5)
                )
            ).scalars().all()
            if failed_execs:
                signals.append(f"recent_failed_executions={len(failed_execs)}")
            open_tasks = (
                await self.db.execute(
                    select(Task).where(
                        Task.project_id == schedule.project_id,
                        Task.status.in_(["pending", "blocked"]),
                    ).limit(10)
                )
            ).scalars().all()
            if open_tasks:
                signals.append(f"open_or_blocked_tasks={len(open_tasks)}")

            rec = await build_health_recommendation(
                self.db,
                project_id=schedule.project_id,
                signals=signals,
                user_id=schedule.user_id,
            )
            ok_auto, reason = can_auto_execute(settings, action_category="schedule.health_check")
            return {
                "workflow": wtype,
                "recommendation_id": rec.id if rec else None,
                "auto_executed": False,  # health reports recommend only
                "level3_note": reason if not ok_auto else "health_check stays recommend-only",
                "executed": True,
            }

        if wtype in {"open_issue_summary", "stale_task_scan", "failure_analysis"}:
            # Reuse monitor scans — produce recommendations, never execute tools from schedule alone
            monitor_result = await monitor_service.run_monitor_pass(
                self.db, user_id=schedule.user_id
            )
            await create_notification(
                self.db,
                title=f"Scheduled workflow: {schedule.name}",
                body=f"Completed {wtype}. See recommendations in Proactive Center.",
                category="scheduled_summary",
                dedupe_key=f"sched.done:{schedule.id}:{datetime.now(UTC).strftime('%Y%m%d%H')}",
                user_id=schedule.user_id,
                project_id=schedule.project_id,
            )
            return {"workflow": wtype, "monitor": monitor_result, "executed": True}

        return {
            "workflow": wtype,
            "executed": False,
            "message": f"Unknown or unsupported workflow_type '{wtype}' — no action taken",
        }


def get_proactive_engine(db: AsyncSession) -> ProactiveEngine:
    return ProactiveEngine(db)


async def enqueue_proactive_tick(db: AsyncSession) -> None:
    """Enqueue a tick job with time-bucket idempotency for multi-worker safety."""
    bucket = datetime.now(UTC).strftime("%Y%m%d%H%M")
    # One tick per minute bucket
    await enqueue_job(
        db,
        job_type=JOB_PROACTIVE_TICK,
        payload={},
        idempotency_key=f"proactive:tick:{bucket}",
        max_attempts=2,
    )
