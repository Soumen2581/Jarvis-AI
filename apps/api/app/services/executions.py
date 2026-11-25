"""Execution session query helpers."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.agent_run import AgentRun
from app.models.command_audit import CommandAudit
from app.models.execution import ExecutionSession
from app.models.task import Task
from app.models.task_dependency import TaskDependency
from app.schemas.execution import ExecutionDetail, ExecutionRead
from app.services import changes as change_service
from app.services import events as event_service
from app.services import review as review_service
from app.services.worktrees import get_worktree_manager


async def list_executions(
    db: AsyncSession,
    *,
    project_id: UUID | None = None,
    limit: int = 50,
) -> list[ExecutionSession]:
    stmt = select(ExecutionSession).order_by(ExecutionSession.created_at.desc()).limit(limit)
    if project_id is not None:
        stmt = stmt.where(ExecutionSession.project_id == project_id)
    result = await db.execute(stmt)
    return list(result.scalars().all())


async def get_execution(db: AsyncSession, execution_id: UUID) -> ExecutionSession | None:
    return await db.get(ExecutionSession, execution_id)


async def get_execution_detail(db: AsyncSession, execution_id: UUID) -> ExecutionDetail | None:
    session = await db.get(ExecutionSession, execution_id)
    if session is None:
        return None
    await db.refresh(session)

    tasks = list(
        (
            await db.execute(
                select(Task)
                .where(Task.execution_session_id == execution_id)
                .order_by(Task.created_at.asc())
            )
        )
        .scalars()
        .all()
    )
    deps = list(
        (
            await db.execute(
                select(TaskDependency).where(TaskDependency.execution_session_id == execution_id)
            )
        )
        .scalars()
        .all()
    )
    runs = list(
        (
            await db.execute(
                select(AgentRun)
                .where(AgentRun.execution_session_id == execution_id)
                .order_by(AgentRun.created_at.desc())
            )
        )
        .scalars()
        .all()
    )
    recent = await event_service.list_events(db, execution_id, after_sequence=0, limit=200)

    worktree = await get_worktree_manager(db).get_for_session(execution_id)
    try:
        changeset = await change_service.aggregate_diff(db, execution_id)
    except Exception:  # noqa: BLE001
        changeset = None
    reviews = await review_service.list_reviews(db, execution_id)
    audits = list(
        (
            await db.execute(
                select(CommandAudit)
                .where(CommandAudit.execution_session_id == execution_id)
                .order_by(CommandAudit.started_at.desc())
                .limit(50)
            )
        )
        .scalars()
        .all()
    )

    base = ExecutionRead.model_validate(session)
    return ExecutionDetail(
        **base.model_dump(),
        tasks=[
            {
                "id": str(t.id),
                "node_key": t.node_key,
                "title": t.title,
                "description": t.description,
                "status": t.status,
                "priority": t.priority,
                "assigned_agent": t.assigned_agent,
                "retry_count": t.retry_count,
                "max_retries": t.max_retries,
                "last_error": t.last_error,
                "extra_data": t.extra_data,
                "started_at": t.started_at.isoformat() if t.started_at else None,
                "completed_at": t.completed_at.isoformat() if t.completed_at else None,
            }
            for t in tasks
        ],
        dependencies=[
            {
                "id": str(d.id),
                "task_id": str(d.task_id),
                "depends_on_task_id": str(d.depends_on_task_id),
            }
            for d in deps
        ],
        agent_runs=[
            {
                "id": str(r.id),
                "task_id": str(r.task_id),
                "agent_type": r.agent_type,
                "status": r.status,
                "model": r.model,
                "tokens_in": r.tokens_in,
                "tokens_out": r.tokens_out,
                "attempt": r.attempt,
                "error": r.error,
                "output_payload": r.output_payload,
                "started_at": r.started_at.isoformat() if r.started_at else None,
                "completed_at": r.completed_at.isoformat() if r.completed_at else None,
            }
            for r in runs
        ],
        recent_events=[
            {
                "id": str(e.id),
                "sequence": e.sequence,
                "event_type": e.event_type,
                "message": e.message,
                "task_id": str(e.task_id) if e.task_id else None,
                "agent_run_id": str(e.agent_run_id) if e.agent_run_id else None,
                "payload": e.payload,
                "created_at": e.created_at.isoformat(),
            }
            for e in recent
        ],
        worktree=worktree.model_dump(mode="json") if worktree else None,
        changeset=changeset,
        reviews=[
            {
                "id": str(r.id),
                "reviewer_agent": r.reviewer_agent,
                "author_agents": r.author_agents,
                "status": r.status,
                "verdict": r.verdict,
                "findings": r.findings,
                "security_concerns": r.security_concerns,
                "quality_notes": r.quality_notes,
                "unintended_changes": r.unintended_changes,
                "summary": r.summary,
                "self_review_blocked": r.self_review_blocked,
                "created_at": r.created_at.isoformat() if r.created_at else None,
                "completed_at": r.completed_at.isoformat() if r.completed_at else None,
            }
            for r in reviews
        ],
        command_audits=[
            {
                "id": str(a.id),
                "argv": a.argv,
                "cwd": a.cwd,
                "status": a.status,
                "exit_code": a.exit_code,
                "stdout": a.stdout[-4000:] if a.stdout else "",
                "stderr": a.stderr[-2000:] if a.stderr else "",
                "denial_reason": a.denial_reason,
                "started_at": a.started_at.isoformat() if a.started_at else None,
                "finished_at": a.finished_at.isoformat() if a.finished_at else None,
            }
            for a in audits
        ],
    )
