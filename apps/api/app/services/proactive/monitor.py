"""Event monitoring — internal signals + optional GitHub polling with checkpoints.

External content is untrusted. No arbitrary command execution from events.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import ExecutionStatus, TaskStatus
from app.models.execution import ExecutionSession
from app.models.proactive import ProactiveEvent, ProactiveEventCheckpoint, ProactiveSetting
from app.models.project import Project
from app.models.task import Task
from app.services.event_bus import publish_system_event
from app.services.proactive.decision import evaluate_event


async def ingest_event(
    db: AsyncSession,
    *,
    source: str,
    event_type: str,
    title: str,
    dedupe_key: str,
    body: str = "",
    project_id: UUID | None = None,
    severity: str = "info",
    payload: dict[str, Any] | None = None,
    untrusted: bool = True,
) -> ProactiveEvent | None:
    existing = await db.scalar(
        select(ProactiveEvent).where(ProactiveEvent.dedupe_key == dedupe_key)
    )
    if existing is not None:
        return None
    row = ProactiveEvent(
        dedupe_key=dedupe_key,
        source=source,
        event_type=event_type,
        title=title,
        body=body,
        project_id=project_id,
        severity=severity,
        payload=payload or {},
        untrusted=untrusted,
    )
    db.add(row)
    await db.flush()
    await publish_system_event(
        db,
        subsystem="proactive.monitor",
        event_type="proactive.event.ingested",
        message=title,
        project_id=project_id,
        payload={"event_id": str(row.id), "source": source, "event_type": event_type},
    )
    return row


async def _get_checkpoint(
    db: AsyncSession,
    *,
    source: str,
    project_id: UUID | None,
    cursor_name: str = "default",
) -> ProactiveEventCheckpoint:
    stmt = select(ProactiveEventCheckpoint).where(
        ProactiveEventCheckpoint.source == source,
        ProactiveEventCheckpoint.cursor_name == cursor_name,
    )
    if project_id is None:
        stmt = stmt.where(ProactiveEventCheckpoint.project_id.is_(None))
    else:
        stmt = stmt.where(ProactiveEventCheckpoint.project_id == project_id)
    row = (await db.execute(stmt.limit(1))).scalar_one_or_none()
    if row is not None:
        return row
    row = ProactiveEventCheckpoint(
        source=source,
        project_id=project_id,
        cursor_name=cursor_name,
        cursor_value="",
    )
    db.add(row)
    await db.flush()
    return row


async def scan_failed_executions(db: AsyncSession) -> list[ProactiveEvent]:
    """Monitor failed executions since checkpoint."""
    created: list[ProactiveEvent] = []
    cp = await _get_checkpoint(db, source="executions", project_id=None, cursor_name="failed")
    since = datetime.fromisoformat(cp.cursor_value) if cp.cursor_value else datetime.now(UTC) - timedelta(days=1)
    if since.tzinfo is None:
        since = since.replace(tzinfo=UTC)

    result = await db.execute(
        select(ExecutionSession)
        .where(
            ExecutionSession.status == ExecutionStatus.FAILED.value,
            ExecutionSession.updated_at >= since,
        )
        .order_by(ExecutionSession.updated_at.asc())
        .limit(50)
    )
    latest = since
    for session in result.scalars().all():
        ts = session.updated_at or session.created_at
        if ts and ts.tzinfo is None:
            ts = ts.replace(tzinfo=UTC)
        if ts and ts > latest:
            latest = ts
        event = await ingest_event(
            db,
            source="executions",
            event_type="execution.failed",
            title=f"Execution failed: {session.request_text[:80]}",
            body=session.error or "Execution failed",
            dedupe_key=f"exec.failed:{session.id}",
            project_id=session.project_id,
            severity="high",
            payload={"execution_session_id": str(session.id)},
            untrusted=False,
        )
        if event:
            created.append(event)
    if latest > since:
        cp.cursor_value = latest.isoformat()
        await db.flush()
    return created


async def scan_stale_tasks(db: AsyncSession, *, older_than_hours: int = 72) -> list[ProactiveEvent]:
    created: list[ProactiveEvent] = []
    cutoff = datetime.now(UTC) - timedelta(hours=older_than_hours)
    result = await db.execute(
        select(Task)
        .where(
            Task.status.in_([TaskStatus.PENDING.value, TaskStatus.BLOCKED.value]),
            Task.updated_at < cutoff,
        )
        .limit(50)
    )
    for task in result.scalars().all():
        event = await ingest_event(
            db,
            source="tasks",
            event_type="task.stale",
            title=f"Stale task: {task.title}",
            body=f"Task stuck in {task.status} since {task.updated_at}",
            dedupe_key=f"task.stale:{task.id}:{task.status}",
            project_id=task.project_id,
            severity="medium",
            payload={"task_id": str(task.id)},
            untrusted=False,
        )
        if event:
            created.append(event)
    return created


async def scan_agent_errors(db: AsyncSession) -> list[ProactiveEvent]:
    """Surface recent failed tasks as agent error signals."""
    created: list[ProactiveEvent] = []
    since = datetime.now(UTC) - timedelta(hours=24)
    result = await db.execute(
        select(Task)
        .where(Task.status == TaskStatus.FAILED.value, Task.updated_at >= since)
        .limit(50)
    )
    for task in result.scalars().all():
        event = await ingest_event(
            db,
            source="agents",
            event_type="agent.error",
            title=f"Agent task failed: {task.title}",
            body=task.last_error or "Agent failure",
            dedupe_key=f"agent.fail:{task.id}",
            project_id=task.project_id,
            severity="high",
            payload={"task_id": str(task.id)},
            untrusted=False,
        )
        if event:
            created.append(event)
    return created


async def poll_github_actions_optional(
    db: AsyncSession,
    *,
    project: Project,
    user_id: UUID | None = None,
) -> list[ProactiveEvent]:
    """Optional GitHub Actions poll — skipped without credentials; never fabricates failures."""
    del user_id
    settings_row = await db.scalar(
        select(ProactiveSetting).where(ProactiveSetting.project_id == project.id).limit(1)
    )
    if settings_row and (not settings_row.monitoring_enabled or settings_row.paused_at):
        return []

    # Attempt read via integration if available; swallow auth miss honestly
    try:
        from app.interfaces.integrations import IntegrationInvokeRequest
        from app.services.integrations import get_integration_service

        if not project.git_url or "github.com" not in (project.git_url or ""):
            return []
        # Parse owner/repo from git URL loosely
        parts = project.git_url.rstrip("/").replace(".git", "").split("github.com/")
        if len(parts) < 2 or "/" not in parts[1]:
            return []
        owner, repo = parts[1].split("/", 1)
        service = get_integration_service(db)
        result = await service.invoke(
            integration_id="github",
            request=IntegrationInvokeRequest(
                capability_id="list_workflows",
                arguments={"owner": owner, "repo": repo, "per_page": 5},
                project_id=project.id,
                dry_run=False,
                approved=False,
            ),
            user_id=None,
        )
        if not result.ok or not result.executed:
            return []
        created: list[ProactiveEvent] = []
        for run in (result.output.get("workflow_runs") or []):
            if run.get("conclusion") != "failure":
                continue
            rid = run.get("id")
            event = await ingest_event(
                db,
                source="github",
                event_type="github.actions.failed",
                title=f"GitHub Actions failed: {run.get('name')}",
                body=f"Branch {run.get('head_branch')} conclusion={run.get('conclusion')}",
                dedupe_key=f"gh.actions.fail:{owner}/{repo}:{rid}",
                project_id=project.id,
                severity="high",
                payload={"workflow_run": run},
                untrusted=True,
            )
            if event:
                created.append(event)
        return created
    except Exception:  # noqa: BLE001
        return []


async def process_unprocessed_events(
    db: AsyncSession,
    *,
    user_id: UUID | None = None,
    limit: int = 25,
) -> dict[str, Any]:
    result = await db.execute(
        select(ProactiveEvent)
        .where(ProactiveEvent.processed.is_(False))
        .order_by(ProactiveEvent.created_at.asc())
        .limit(limit)
    )
    events = list(result.scalars().all())
    recommendations = 0
    for event in events:
        rec = await evaluate_event(db, event, user_id=user_id)
        event.processed = True
        event.processed_at = datetime.now(UTC)
        if rec:
            recommendations += 1
    await db.flush()
    return {"events_processed": len(events), "recommendations": recommendations}


async def run_monitor_pass(db: AsyncSession, *, user_id: UUID | None = None) -> dict[str, Any]:
    failed = await scan_failed_executions(db)
    stale = await scan_stale_tasks(db)
    agents = await scan_agent_errors(db)
    github_events: list[ProactiveEvent] = []
    projects = (
        await db.execute(select(Project).where(Project.status == "active").limit(20))
    ).scalars().all()
    for project in projects:
        github_events.extend(await poll_github_actions_optional(db, project=project, user_id=user_id))
    processed = await process_unprocessed_events(db, user_id=user_id)
    return {
        "ingested": {
            "failed_executions": len(failed),
            "stale_tasks": len(stale),
            "agent_errors": len(agents),
            "github": len(github_events),
        },
        **processed,
    }
